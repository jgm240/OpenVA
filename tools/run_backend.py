"""PyInstaller entry point for the frozen macOS backend. `openva.__main__` runs `main()` as soon as it's
imported (so it behaves the same whether invoked via `-m openva` or frozen into a standalone executable)."""
import multiprocessing

multiprocessing.freeze_support()   # required for a frozen app: without it, any multiprocessing helper process
                                    # (e.g. the resource tracker some of our dependencies start) re-launches this
                                    # same executable, which then fails parsing its interpreter-style flags as ours
import openva.__main__  # noqa: F401
