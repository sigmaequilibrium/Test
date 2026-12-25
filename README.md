# 20x20 Machine-Learning Pathfinding Simulator

This project provides a **fully customizable pathfinding simulation** on a fixed **20x20 grid**, trained using a reinforcement learning algorithm (**Q-learning**).

## Two projects in this repository

- Pathfinding simulator: `run_sim.py` and `simulator/`, described on this page.
- Photonic Wetware Core: a 3D concept model in `biocpu/` that you explore in the browser. It has its own page: [biocpu/README.md](biocpu/README.md).

To see the 3D model, start its preview server and open the address it prints. This needs Node.js and a network connection:

```bash
node biocpu/tools/serve.cjs
```

## What it does

- Simulates an agent navigating from a start cell (`S`) to a goal cell (`G`) on a 20x20 map.
- Supports random map generation with configurable wall density.
- Supports loading a custom 20x20 obstacle map from a file.
- Trains with Q-learning and then runs a greedy policy rollout to show the learned path.
- Exposes tuning knobs for learning parameters and simulation settings.

## Quick start

```bash
python run_sim.py --episodes 3000 --wall-density 0.18 --seed 7
```

## Reading the output

The map shows the start (`S`), the goal (`G`), the walls (`#`) and the learned path (`*`). Below it are three lines:

- `Solved`: `True` when the learned policy itself reaches the goal. In every cell it takes the action with the highest learned value. `False` means that it got stuck: at a wall or the edge of the map, in a circle, at a move it learned nothing about, or out of steps. More episodes often help. Some random maps have no route at all.
- `Path length`: the number of steps from `S` to `G`. On an unsolved run it counts the steps until the policy got stuck. No path is drawn then. `A` marks the last cell, unless that is still the start.
- `Training`: `solved_episodes` counts the training episodes that reached the goal, and `best_steps` is the shortest of them. Training also makes random moves (`--epsilon`), so it can reach the goal while `Solved` is still `False`.

## Customization options

### Environment

- `--start X Y` start coordinate (default: `0 0`)
- `--goal X Y` goal coordinate (default: `19 19`)
- `--wall-density FLOAT` random obstacle density for generated maps, from 0 to just under 0.6
- `--grid-file PATH` load an exact 20x20 grid using:
  - `.` for empty cell
  - `#` for wall

Coordinates run from 0 to 19. The start and the goal must be different cells.

### Learning hyperparameters

- `--episodes INT` number of training episodes
- `--max-steps INT` max steps per episode and rollout
- `--alpha FLOAT` learning rate
- `--gamma FLOAT` discount factor
- `--epsilon FLOAT` initial exploration rate
- `--epsilon-decay FLOAT` per-episode epsilon decay
- `--min-epsilon FLOAT` lower bound for epsilon
- `--seed INT` deterministic random seed

The rates `--alpha`, `--gamma`, `--epsilon`, `--epsilon-decay` and `--min-epsilon` go from 0 to 1. `--episodes` takes 0 or more, `--max-steps` 1 or more. Any other value stops the program with a message that says why.

## Example with a custom map

`my_map.txt` must contain exactly 20 lines of 20 chars each.

```bash
python run_sim.py --grid-file my_map.txt --start 0 0 --goal 19 19 --episodes 5000
```

## Running tests

```bash
python -m unittest
```

The tests for `biocpu/` also need Node.js.

## Files from an earlier demo

`simulator/car.py` and `simulator/track.py` belong to an earlier text-based driving demo. Nothing uses them now.
