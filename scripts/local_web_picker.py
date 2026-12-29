"""Native one-folder chooser (separate process: GUI must run on its main thread)."""
from __future__ import annotations
import json
from pathlib import Path
import subprocess
import sys


# Report a font problem before showing any picker. The parent can retry once
# with the distribution's Tk, without sharing browser or vault state.
RETRY_SYSTEM_TK = 78
NO_SYSTEM_TK = 79


def choose(title):
    if sys.platform == 'darwin':
        script = 'on run argv\nPOSIX path of (choose folder with prompt (item 1 of argv))\nend run'
        output = subprocess.run(['/usr/bin/osascript', '-e', script, title], capture_output=True, text=True)
        if output.returncode:
            if '(-128)' in output.stderr:
                return None
            raise RuntimeError('The macOS folder picker failed.')
        return output.stdout.removesuffix('\n')
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError:
        if sys.platform.startswith('linux') and sys.flags.isolated:
            raise SystemExit(NO_SYSTEM_TK)
        raise
    gui = tk.Tk()
    try:
        gui.withdraw()
        if sys.platform.startswith('linux') and not sys.flags.isolated:
            # Some Python builds ship Tk without Xft. Chinese folder names
            # then have zero pixel width, even with CJK fonts installed.
            system = Path('/usr/bin/python3')
            if (system.is_file() and not system.samefile(sys.executable)
                    and not int(gui.tk.call('font', 'measure', 'TkDefaultFont', '目录'))):
                raise SystemExit(RETRY_SYSTEM_TK)
        gui.attributes('-topmost', True)
        return filedialog.askdirectory(parent=gui, title=title, mustexist=True) or None
    finally:
        gui.destroy()


if __name__ == '__main__':
    if sys.argv[1] == '--error':
        import tkinter as tk
        from tkinter import messagebox
        gui = tk.Tk()
        try:
            gui.withdraw()
            messagebox.showerror('Yorevia Web', sys.argv[2], parent=gui)
        finally:
            gui.destroy()
    else:
        print(json.dumps(choose(sys.argv[1]), ensure_ascii=False))
