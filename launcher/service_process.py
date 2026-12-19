"""A service process: a program the Launcher runs in the background. It should run until the Launcher
stops it; when it ends by itself, how_it_ended says so, and the Launcher decides what to do.

Knows nothing of what the program is for."""
import os
import subprocess

# How much of the end of its output is looked at for the reason it ended
OUTPUT_END = 4096
# After SIGTERM, how long until it is killed
STOP_TIMEOUT = 3


class ServiceProcess:
    def __init__(self, name, command, log, output_path, env=None):
        """The program *name*, run with the arguments *command* (and the environment *env*), its
        output written to the file *output_path*. *log* is called with what happens to it."""
        self.name, self.command, self.log = name, command, log
        self.output_path, self.env = output_path, env
        self.process = None

    def start(self):
        with open(self.output_path, "wb") as output:
            # A session of its own: the terminal's signals are not for it
            self.process = subprocess.Popen(self.command, stdin=subprocess.DEVNULL, stdout=output,
                                            stderr=output, env=self.env, start_new_session=True)
        self.log(f"{self.name}: started, pid {self.process.pid}")

    def how_it_ended(self):
        """When it was started and has ended by itself: the program, its exit code and the last line
        of its output, for the user. Else None."""
        if self.process is None or self.process.poll() is None:
            return None
        text = f"{self.name} ended with code {self.process.returncode}"
        try:
            with open(self.output_path, "rb") as f:
                f.seek(max(0, f.seek(0, os.SEEK_END) - OUTPUT_END))
                lines = f.read(OUTPUT_END).decode(errors="replace").split("\n")
        except OSError as e:
            return f"{text}; its output cannot be read: {e}"
        lines = ["".join(c for c in line if c.isprintable()).strip() for line in lines]
        last = next(filter(None, reversed(lines)), None)
        return f"{text}: {last}" if last else text

    def stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process = None
