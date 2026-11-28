import sys

if "--print" in sys.argv:
    from .core import main_print
    main_print()
else:
    from .widget import main
    main()
