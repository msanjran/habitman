'''
    Gist of CLI script...
        -> create a habit (if none)
        -> create an instance (if none)
        -> initialise metrics of that instance...
        Make it look super nice...
        -> inspired by the computerspielmuseum 
    
        OK in a flowchart:
        1. load in the habit db 
            -> is it empty? create a habit... [top->sub->subsub->... up to a level...]
            -> test: if this is empty, then all tables should be empty...
            -> if it isn't empty: display 'top' level habits
            -> option to display the whole tree
        2. OK once chosen...
            -> add an instance of that habit
                -> if only metric is it being done -> give datetime option; 
                -> also generally give option to add a metric... -> naturally update the tables
                -> max of 10 metrics per habit? for now..
            -> add another instance... & so on...
            -> have a max number of instances added per day [for single habit, say 10? what habit would you even track...]
                -> bc in that case, if smth is that often, just track the number of times you did it...
            -> option to go back and not add an instance of that habit.. (pick another..)
        3. option to leave at any time on display (CTRL+C) -> warning before leaving...
        4. metric analysis...
            -> todo: & to think about...
'''
import sys

from habitman.db import connect, make_databases


def main():
    # `habitman gui` / `habitman gui --dev`: the Flet app manages its own connection
    if len(sys.argv) > 1 and sys.argv[1] == "gui":
        try:
            from habitman.gui import run
        except ImportError:
            print("The GUI isn't installed. Reinstall with it:\n"
                    '  uv tool install --force "habitman[ai,gui] @ git+https://github.com/msanjran/habitman"')
            raise SystemExit(1)
        run(dev="--dev" in sys.argv[2:])
        return None

    # imported here, so `habitman gui` doesn't load the terminal UI (questionary, Rich, the assistant)
    from habitman.cli import main_menu

    conn = connect()
    try:
        make_databases(conn)
        main_menu(conn)
    # except KeyboardInterrupt:
    #     print(f'bye..')
    finally:
        conn.close()

    return None


if __name__ == "__main__":
    main()