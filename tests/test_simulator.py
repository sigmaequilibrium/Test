import contextlib
import io
import re
import shlex
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from simulator.grid import GridWorld
from simulator.qlearning import QLearningPathfinder
from simulator.simulator import main, run_simulation


def run_cli(*args):
    """Run run_sim.py's main() with these arguments and return (exit code, stdout, stderr)."""
    out, err, code = io.StringIO(), io.StringIO(), 0
    with mock.patch.object(sys, "argv", ["run_sim.py", *args]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            main()
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class GridWorldTests(unittest.TestCase):
    def test_requires_20x20(self):
        with self.assertRaises(ValueError):
            GridWorld(width=10, height=20)

    def test_start_and_goal_must_differ(self):
        with self.assertRaises(ValueError):
            GridWorld(start=(5, 5), goal=(5, 5))

    def test_random_map_needs_a_density_in_range(self):
        for density in (-0.1, 0.6, float("nan")):
            with self.subTest(density=density), self.assertRaises(ValueError):
                GridWorld.random(wall_density=density)

    def test_transition_hits_wall(self):
        env = GridWorld(walls={(1, 0)})
        next_state, reward, done = env.transition((0, 0), 3)
        self.assertEqual(next_state, (0, 0))
        self.assertEqual(reward, -5.0)
        self.assertFalse(done)


class QLearningTests(unittest.TestCase):
    def test_finds_path_in_open_grid(self):
        env = GridWorld(walls=set())
        agent = QLearningPathfinder(env, epsilon_decay=0.99, seed=1)
        stats = agent.train(episodes=2500, max_steps_per_episode=200)
        path, solved = agent.greedy_path(max_steps=200)

        self.assertGreater(stats.solved_episodes, 0)
        self.assertTrue(solved)
        self.assertEqual(path[0], env.start)
        self.assertEqual(path[-1], env.goal)
        self.assertEqual(len(path) - 1, 38)  # the shortest route across an open map

    def test_an_agent_that_learned_nothing_is_not_solved(self):
        # from (5, 10) the goal is straight up, so even the untrained table's tie-break (action 0, up) would arrive
        for start, goal in (((0, 0), (19, 19)), ((5, 10), (5, 0))):
            for alpha, episodes in ((0.1, 0), (0.0, 50)):
                with self.subTest(start=start, alpha=alpha, episodes=episodes):
                    agent = QLearningPathfinder(GridWorld(start=start, goal=goal), alpha=alpha, seed=3)
                    agent.train(episodes=episodes)
                    _, solved = agent.greedy_path()
                    self.assertFalse(solved)

    def test_solved_means_the_top_action_alone_arrives(self):
        def arrives(agent):
            state = agent.env.start
            for _ in range(400):
                values = agent.q_table[state[1]][state[0]]
                state, _, done = agent.env.transition(state, values.index(max(values)))
                if done:
                    return True
            return False

        # on these maps the policy does not arrive after 500 episodes, and does after 2500
        for seed in (0, 12, 23):
            for episodes, expected in ((500, False), (2500, True)):
                with self.subTest(seed=seed, episodes=episodes):
                    agent = QLearningPathfinder(GridWorld.random(wall_density=0.2, seed=seed), seed=seed)
                    agent.train(episodes=episodes)
                    self.assertEqual(arrives(agent), expected)
                    _, solved = agent.greedy_path()
                    self.assertEqual(solved, expected)

    def test_rates_must_be_between_0_and_1(self):
        for name in ("alpha", "gamma", "epsilon", "epsilon_decay", "min_epsilon"):
            for value in (-0.1, 1.5, float("nan")):
                with self.subTest(name=name, value=value), self.assertRaisesRegex(ValueError, "^" + name):
                    QLearningPathfinder(GridWorld(), **{name: value})


class IntegrationTests(unittest.TestCase):
    def test_run_simulation(self):
        result = run_simulation(
            episodes=2500,
            max_steps=200,
            wall_density=0.0,
            seed=42,
        )
        self.assertTrue(result.solved)
        self.assertEqual(result.path_length, 38)
        self.assertEqual(result.rendered_grid.count("*"), 37)  # the cells between the start and the goal
        self.assertIn("S", result.rendered_grid)
        self.assertIn("G", result.rendered_grid)

    def test_an_unsolved_run_ends_where_the_policy_gets_stuck(self):
        for reason, options, steps, (x, y) in (
            ("in a circle", {"episodes": 50, "seed": 4}, 19, (1, 12)),
            ("at the edge of the map", {"episodes": 500, "seed": 8}, 7, (3, 0)),
            ("at a move it learned nothing about", {"episodes": 20, "seed": 15}, 17, (8, 3)),
            ("out of steps", {"episodes": 300, "seed": 2, "wall_density": 0.0, "max_steps": 15}, 15, (7, 0)),
        ):
            with self.subTest(reason):
                result = run_simulation(**options)
                self.assertFalse(result.solved)
                self.assertEqual(result.path_length, steps)
                self.assertNotIn("*", result.rendered_grid)
                self.assertEqual(result.rendered_grid.split("\n")[y][x], "A")

    def test_readme_quick_start_solves_its_grid(self):
        readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")
        command = re.search(r"^python run_sim\.py (.+)$", readme, re.M).group(1)
        code, out, _ = run_cli(*shlex.split(command))
        self.assertEqual(code, 0)
        self.assertIn("Solved: True", out)


class CommandLineTests(unittest.TestCase):
    def test_bad_options_give_a_usage_error_that_says_why(self):
        for args, reason in (
            (["--start", "20", "0"], "within the 20x20 grid"),
            (["--start", "5", "5", "--goal", "5", "5"], "different cells"),
            (["--wall-density", "0.6"], "wall_density"),
            (["--alpha", "1.5"], "alpha"),
            (["--gamma", "1.1"], "gamma"),
            (["--episodes", "-5"], "episodes"),
            (["--max-steps", "0"], "max steps"),
            (["--grid-file", "no-such-map.txt"], "no-such-map.txt"),
            (["--grid-file", ""], "name is empty"),
        ):
            with self.subTest(args=args):
                code, out, err = run_cli(*args)
                self.assertEqual(code, 2)
                self.assertEqual(out, "")
                self.assertIn(reason, err.splitlines()[-1])

    def test_the_lowest_allowed_values_run(self):
        code, out, _ = run_cli("--episodes", "0", "--max-steps", "1", "--wall-density", "0")
        self.assertEqual(code, 0)
        self.assertIn("Solved: False\nPath length: 0\n", out)

    def test_map_file_encodings(self):
        rows = ["...#" + "." * 16] + ["." * 20] * 19
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "map.txt"
            path.write_text("\n".join(rows), encoding="utf-8-sig")  # with a byte order mark
            code, out, _ = run_cli("--grid-file", str(path), "--episodes", "0")
            self.assertEqual(code, 0)
            self.assertEqual(out.splitlines()[0], "S" + rows[0][1:])

            path.write_text("\n".join(rows), encoding="utf-16")
            code, _, err = run_cli("--grid-file", str(path), "--episodes", "0")
            self.assertEqual(code, 2)
            self.assertIn("UTF-8", err.splitlines()[-1])


if __name__ == "__main__":
    unittest.main()
