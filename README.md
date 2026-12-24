# habitman

A local, terminal-based habit tracker app. Made for fun, and hopefully of some use.

Very flexible; up to the user what to record. 

I've added a vibe-coded GUI to it that follows the same functionality as the CLI. The install for the GUI-version can be seen [below](#gui-update). 

## Breakdown

- **habits**: These are stored with some ancestry (purely) for organisation, e.g., `fitness -> running -> long run`. There are no features at the moment that otherwise rely on the tree structure.
- **metrics**: By default, only the time that the habit was logged at is tracked (unless otherwise specified). Each habit can have an arbitrary number of metrics to track (defined at 'creation' of the habit, and at any point). Values can be stored in three formats: numbers (e.g., weight, reps), text (e.g., category of book one reads), or a yes/no.
- **logging**: Each 'instance' of you performing a habit, can be logged. These can be viewed in tabular format. 
- **visualisation**: A simple plotter to track progress in your habits.

## Install

### Using `uv`

You need [uv](https://docs.astral.sh/uv/) (it installs Python for you if needed):

```
curl -LsSf https://astral.sh/uv/install.sh | sh
uv tool install git+https://github.com/msanjran/habitman
```

Then run:
```
habitman
```

To update later on:
```
uv tool upgrade habitman
```

### Old-fashioned way

If you already have Python 3.11 or newer, you can install with pip instead:

```
git clone https://github.com/msanjran/habitman
cd habitman
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install .
habitman
```

Whenever opening a new terminal, activate the environment again before running it:

```
cd habitman
source .venv/bin/activate
habitman
```

To update: `git pull`, then `pip install .` again.

## Usage

From the main menu:

- **habit**: Create habits and sub-habits, browse the tree, manage metrics
- **log**: Record that you did a habit, and view past logs as a table
- **visualise**: Plot a metric over time, or how often you've done a habit.
- **assistant (optional, see below)**: Use an AI-agent to handle the habit tracking.

Use the arrow keys and Enter to choose, and Ctrl+C to go back or quit.

## Your data

Database itself is stored in `~/.habitman/habitman.db`.
To back up, copy that file somewhere safe. To move it to a new computer, copy it
into the same place there.

## Development

```
git clone https://github.com/msanjran/habitman
cd habitman
python -m venv .venv && source .venv/bin/activate
pip install -e ".[ai,gui,dev]" # take extensions you want
habitman
```

## Using the AI agent

An AI-agent can additionally be used here through `ollama`. 
Everything runs on your computer; nothing is sent to the cloud.
It is optional, whether or not you want to use it. 

Its setup is in the following:
1. Install `ollama` locally [here](https://ollama.com/download)
2. Open the `ollama` app or start a new terminal and run `ollama serve` so it runs in the background.
3. Download the model from a new terminal with `ollama pull "qwen3.5:4b"` (~ 4 GB).
    - In principle, you could use any agent (see [here](https://ollama.com/search)), this is just the one I've tested it on...
4. Update your habitman install:
    - `uv`: `uv tool install "habitman[ai] @ git+https://github.com/msanjran/habitman"`
    - `git`:
        - `git pull` (if you haven't already)
        - `pip install -e ".[ai]"` from your `venv`
5. Try out the assistant!

Functionality is restricted to only calling certain tools. 

Actions that write/modify/delete items in the database require confirmation; read-only actions do not.

## GUI update

I've added a GUI to it. This is very vibe coded How to access?

If you've already git pulled, you should run 
```
pip install -e ".[gui]"
```
or 
```
uv tool install --force "habitman[gui] @ git+https://github.com/msanjran/habitman"
```
Note that if you want the other extensions (the ai agent, and dev version where you can run tests) then use the relevant square brackets for your use case: `[gui,ai,dev]`.

To run the GUI version simply do
```
habitman gui
```

## Known issues

- **Issue:** The plotting window in the CLI freezes when you close it using the [x] button
    - **Current solution**: This is a matplotlib issue, and the plotting feature is quite WIP. Don't use that button, press `Esc/Enter/q` to exit it. The window doesn't close and hides in the back until you exit the program completely, but making another plot simply replaces the 'frozen' window. 

## License
 
MIT. See [LICENSE](LICENSE).