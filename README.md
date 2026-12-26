# AC Trainer

A Python-based external trainer for **AssaultCube**, featuring a configurable Tkinter interface, visual overlays, gameplay modifications, and persistent configuration profiles.

> [!WARNING]
> **Disclaimer**
>
> This project is provided strictly for educational and research purposes. We do not support, encourage, or promote cheating, unfair gameplay, or violations of game rules and terms of service. The software is intended for learning about Python, Windows APIs, process memory, reverse engineering, and graphical user interfaces. Use it only in environments where you have explicit permission to do so. The author assumes no responsibility for misuse or consequences resulting from its use.

## Features

### Aim
- Aimbot
- Triggerbot
- Configurable field of view (FOV)
- Aim smoothing
- Adjustable aim regions:
  - Head
  - Neck
  - Chest
  - Legs
- Configurable aim key
- Team filtering
- Visibility checking
- Optional visibility-independent targeting

### Visuals
- ESP overlay
- Player bounding boxes
- Player names
- Health indicators
- Teammate visibility toggle
- Separate enemy and teammate colors
- Different colors for visible and hidden players
- Transparent, always-on-top overlay

### Player
- Bunnyhop
- No recoil
- No knockback
- Fly (noclip)
- Freeze health
- Freeze armor
- Freeze ammunition
- Custom health, armor, magazine, and reserve ammunition values
- One-time value modification

### Configuration System
- Save configurations as JSON
- Load existing configurations
- Delete configurations
- Multiple configuration profiles
- Automatically remember the last loaded configuration
- Persistent feature settings
- Persistent key bindings
- Persistent visual settings

### Interface
- Tkinter-based graphical interface
- Dark blue and black theme
- Separate Aim, Visuals, Player, and Config tabs
- Customizable keyboard bindings
- INSERT key to toggle the menu
- Always-on-top menu
- Real-time status messages

## Requirements

- Windows 10 / Windows 11 (64-bit)
- Python 3.x
- AssaultCube
- Required Python packages

## Dependencies

Install the required packages:

```bash
pip install pymem
```

The following modules are also used:

- `ctypes`
- `json`
- `math`
- `os`
- `struct`
- `threading`
- `tkinter`
- `wintypes`

Most of these modules are included with Python's standard library.

## Project Structure

```text
AC-Trainer/
│
├── main.py
│
└── README.md
```

The `configs` directory is generated automatically when saving a configuration.

## Technical Overview

The project demonstrates several Windows and Python programming concepts:

- Windows API interaction through `ctypes`
- External process interaction using `pymem`
- Process and module identification
- Memory reading and writing
- Matrix-based world-to-screen projection
- Keyboard hooks and input detection
- Transparent overlay windows
- Multithreading
- JSON serialization and configuration management
- Tkinter GUI development

## Controls

| Key | Function |
|---|---|
| INSERT | Toggle the interface |
| Configured aim key | Aim activation |
| SPACE | Bunnyhop activation when enabled |
| Custom key bindings | Toggle individual features |

All feature bindings can be customized through the interface.

## Configuration

Configuration profiles are stored in the `configs/` directory as JSON files.

Each profile can store:

- Feature states
- FOV and smoothing values
- Key bindings
- Aim region
- ESP colors
- Custom player values

## Educational Purpose

This project can serve as a practical example of:

1. Python application development.
2. Windows API programming.
3. Process introspection.
4. Memory representation and data structures.
5. Basic 3D mathematics.
6. GUI and overlay development.
7. Configuration persistence.

## Disclaimer & Responsibility

This software is an independent educational project and is not affiliated with or endorsed by AssaultCube or its developers.

**Fair play matters.** Do not use this project to disrupt public multiplayer matches or negatively affect other players.

---

**Project:** AC Trainer  
**Language:** Python  
**Interface:** Tkinter  
**Platform:** Windows  
**License:** Not specified
