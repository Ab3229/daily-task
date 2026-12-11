# daylight — personal daily task manager

A simple, sign-in-free task manager. Tasks and daily reflections are saved in one shared SQLite workspace.

## Run on Windows

1. Install Python 3.10 or newer.
2. Double-click `run.bat`, or run `python server.py` in this folder.
3. Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

## Deploy on Render

This folder includes a Render Blueprint. Put its contents in a GitHub repository, then create a Blueprint on Render from that repository. The included configuration uses a persistent disk so tasks survive restarts; Render's paid Starter service is required for persistent disks.

## Features

- Dashboard, Today, My Tasks, monthly calendar, task history, analytics, and daily reflections.
- Create, edit, complete, carry forward, reschedule, search, filter, and delete tasks.
- Light and dark themes with a responsive layout.
- Existing tasks and reflections are migrated automatically when the app starts.

## Important

There is no sign-in or access control. Anyone who can reach the hosted website can view, add, edit, and delete all workspace tasks and reflections. Do not enter private information or publish this app unless you are comfortable with that.
