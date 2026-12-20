# Interfaces

Use bash start_terminal.sh or bash start_launcher.sh from the package folder after setup_online.sh has selected and verified a native Python 3.12. First-start and source selection: ../docs/installation.md. Terminal operation: ../docs/terminal_guide.md. Both interfaces share configurations and stage versions. Ctrl+L fully repaints the terminal; changing source selections does not install dependencies. No embedded Python or offline dependency collection is included.


## Relative location and run versions

Relative location settings follow the execution order: **05-1 ph2dt** builds event pairs and catalog differential times (`dte.ct`), **05-2 Cross-correlation** refines paired phase time differences into `dte.cc`, and **05-3 hypoDD** solves relative locations. The numerical execution order is unchanged. These filenames are the package equivalents of `dt.ct` and `dt.cc`.

Input/output versions are selected from **Run and logs / Input and output versions** (terminal: **Run / logs**, then the same button). Select completed upstream versions, choose a new output version, save the settings, then preview the resolved input chain before running. No separate Versions page is needed. Existing settings keys and result folders are unchanged.

Set `bootstrap.iteration_timeout_s: Inf` for no per-trial time limit, or use a positive integer number of seconds. The default remains 600 seconds per trial. There is no overall bootstrap batch timeout. Stop still terminates the running workflow. In the graphical interface, select Inf from the editable timeout dropdown; in the terminal form, enter Inf in the timeout field.
