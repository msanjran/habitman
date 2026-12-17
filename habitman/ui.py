'''
    UI stuff to share across the app's menus

    Did this since I wanted the agent stuff to not be in CLI, rather in separate module

    Perhaps it's wise to separate all the menus out too tbh...
'''
from rich.console import Console
from rich.rule import Rule
from questionary import Style

CONSOLE = Console() 

YOU_COLOUR = "#5f87d7"
AGENT_COLOUR = "#ff8700"

YOU_STYLE = Style([
    ("qmark", f"fg:{YOU_COLOUR}"),         # blue
    ("question", f"fg:{YOU_COLOUR} bold"), # blue
    ("answer", "noinherit"),         # normal terminal tex
])

def screen(*header: str) -> None:
    ''' 
    Clear terminal and display where we are... 
    joins strings via a '>'
    '''
    CONSOLE.clear()
    CONSOLE.print("\n"*2)
    CONSOLE.print(Rule(" > ".join(header)), style="magenta")
    # todo: maybe make reminder for CTRL+C to exit explicit here...
    # todo: add header here?
    return None

def screen_habit_header(habit_path: list[str]) -> None:
    CONSOLE.print(Rule(" > ".join(habit_path)), style="cyan")
    return None