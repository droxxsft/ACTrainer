import ctypes
import json
import math
import os
import struct
import threading
import tkinter as tk
from ctypes import wintypes
from tkinter import colorchooser, messagebox, ttk

import pymem
import pymem.process

# ---------- offsets ----------
LOCAL_PLAYER, PLAYER_LIST, PLAYER_COUNT, VIEW_MATRIX = 0x17E0A8, 0x18AC04, 0x18AC0C, 0x17DFD0
FRAME_COUNTER = 0x17F10C
HEAD, FEET, YAW, PITCH, HEALTH, NAME, TEAM = 0x4, 0x28, 0x34, 0x38, 0xEC, 0x205, 0x30C
LAST_VISIBLE = 0xE4
STATE, ALIVE, EDITING = 0x76, 0, 4  # one byte; editing mode = free flight
GUNS, GUN_SIZE, GUN_COUNT, GUN_RECOIL = 0x16BCC0, 0x68, 9, 0x54  # recoil field pushes you back
ARMOR, CURRENT_WEAPON = 0xF0, 0x364
RESERVE_PTR, MAG_PTR = 0x10, 0x14  # inside the weapon object
RECOIL_CODE = 0xC2EC3  # instruction that stores the new pitch after a shot
RECOIL_ORIGINAL = bytes.fromhex("F30F115638")  # movss [esi+38h], xmm2
RECOIL_NOP = bytes([0x90]) * 5

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(SCRIPT_DIR, "configs")
LAST_FILE = os.path.join(CONFIG_DIR, "last.txt")  # name of the config loaded at startup
VK_ESCAPE, VK_SPACE, VK_INSERT, VK_RBUTTON = 0x1B, 0x20, 0x2D, 0x02

ctypes.windll.shcore.SetProcessDpiAwareness(2)
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

pm = pymem.Pymem("ac_client.exe")
base = pymem.process.module_from_name(pm.process_handle, "ac_client.exe").lpBaseOfDll
game = user32.FindWindowW(None, "AssaultCube")

# ---------- physical SPACE detection ----------
# The script sends its own space presses, so GetAsyncKeyState cannot tell whether
# the user is still holding the key. A keyboard hook ignores injected events.
space_held = False


class KeyboardEvent(ctypes.Structure):
    _fields_ = [("vk", wintypes.DWORD), ("scan", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


HookProc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HookProc, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
kernel32.GetModuleHandleW.restype = wintypes.HMODULE


def on_key(code, wparam, lparam):
    global space_held
    if code == 0:
        event = ctypes.cast(lparam, ctypes.POINTER(KeyboardEvent)).contents
        if event.vk == VK_SPACE and not event.flags & 0x10:  # 0x10 = injected
            space_held = wparam in (0x100, 0x104)  # key down messages
    return user32.CallNextHookEx(None, code, wparam, lparam)


hook_proc = HookProc(on_key)


def hook_thread():
    user32.SetWindowsHookExW(13, hook_proc, kernel32.GetModuleHandleW(None), 0)
    message = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
        pass


threading.Thread(target=hook_thread, daemon=True).start()

# ---------- settings ----------
root = tk.Tk()
root.title("AC Trainer")
root.attributes("-topmost", True)
root.resizable(False, False)

FEATURES = {
    "esp": ("ESP", True),
    "show_team": ("Show teammates", True),
    "aimbot": ("Aimbot", False),
    "ignore_team": ("Ignore teammates", True),
    "always_aim": ("Aimbot always on", False),
    "through_walls": ("Aim through walls", False),
    "triggerbot": ("Triggerbot", False),
    "bhop": ("Bunnyhop (hold SPACE)", False),
    "no_recoil": ("No recoil", False),
    "no_knockback": ("No knockback", False),
    "fly": ("Fly (noclip)", False),
    "freeze_health": ("Freeze health", False),
    "freeze_armor": ("Freeze armor", False),
    "freeze_ammo": ("Freeze ammo", False),
}
options = {key: tk.BooleanVar(value=default) for key, (_, default) in FEATURES.items()}
fov = tk.IntVar(value=30)
smooth = tk.IntVar(value=1)
AIM_REGIONS = {"Head": 1.0, "Neck": 0.85, "Chest": 0.65, "Legs": 0.3}  # feet = 0, head = 1
region = tk.StringVar(value="Head")
COLOR_FIELDS = {"enemy_visible": ("Enemy visible", "#ff0000"), "enemy_hidden": ("Enemy hidden", "#ffff00"),
                "team_visible": ("Team visible", "#00bfff"), "team_hidden": ("Team hidden", "#4682b4")}
colors = {key: default for key, (_, default) in COLOR_FIELDS.items()}
color_buttons = {}
VALUE_FIELDS = {"health": ("Health", 100), "armor": ("Armor", 100),
                "mag": ("Ammo in magazine", 30), "reserve": ("Reserve ammo", 90)}
values = {key: tk.StringVar(value=str(default)) for key, (_, default) in VALUE_FIELDS.items()}
binds = {key: 0 for key in FEATURES}  # 0 = not bound
binds["aim_key"] = VK_RBUTTON
config_name = tk.StringVar(value="default")
bind_buttons = {}
waiting_for = None  # setting that is waiting for a new key
status = tk.StringVar(value="INSERT: open menu / back to game")


def key_name(vk):
    mouse = {0: "None", 1: "Mouse 1", 2: "Mouse 2", 4: "Mouse 3", 5: "Mouse 4", 6: "Mouse 5"}
    if vk in mouse:
        return mouse[vk]
    buffer = ctypes.create_unicode_buffer(32)
    scan = user32.MapVirtualKeyW(vk, 0)
    if user32.GetKeyNameTextW(scan << 16, buffer, 32):
        return buffer.value
    return f"Key {vk}"


def refresh_buttons():
    for key, button in bind_buttons.items():
        button.config(text=key_name(binds[key]))


def start_bind(key):
    global waiting_for
    waiting_for = key
    bind_buttons[key].config(text="Press a key...")
    status.set("ESC clears the bind")


def config_path(name):
    return os.path.join(CONFIG_DIR, name + ".json")


def clean_name():
    name = "".join(c for c in config_name.get() if c.isalnum() or c in " -_").strip()
    name = name or "default"
    config_name.set(name)
    return name


def list_configs():
    if not os.path.isdir(CONFIG_DIR):
        return []
    return sorted(f[:-5] for f in os.listdir(CONFIG_DIR) if f.endswith(".json"))


def remember(name):
    with open(LAST_FILE, "w", encoding="utf-8") as file:
        file.write(name)


def delete_config():
    name = clean_name()
    if not os.path.isfile(config_path(name)):
        status.set("Config not found")
    elif messagebox.askyesno("Delete config", f"Delete '{name}'?", parent=root):
        os.remove(config_path(name))
        config_box.config(values=list_configs())
        status.set(f"Deleted: {name}")


def save_config():
    data = {"options": {k: v.get() for k, v in options.items()},
            "fov": fov.get(), "smooth": smooth.get(), "binds": binds, "region": region.get(), "colors": colors,
            "values": {k: v.get() for k, v in values.items()}}
    name = clean_name()
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(config_path(name), "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
    remember(name)
    config_box.config(values=list_configs())
    status.set(f"Saved: {name}")


def load_config():
    name = clean_name()
    try:
        with open(config_path(name), encoding="utf-8") as file:
            data = json.load(file)
        for key, value in data.get("options", {}).items():
            if key in options:
                options[key].set(value)
        fov.set(data.get("fov", 30))
        smooth.set(data.get("smooth", 1))
        if data.get("region") in AIM_REGIONS:
            region.set(data["region"])
        for key, value in data.get("values", {}).items():
            if key in values:
                values[key].set(value)
        binds.update({k: v for k, v in data.get("binds", {}).items() if k in binds})
        colors.update({k: v for k, v in data.get("colors", {}).items() if k in colors})
        refresh_colors()
        refresh_buttons()
        remember(name)
        status.set(f"Loaded: {name}")
    except FileNotFoundError:
        status.set(f"No config named {name}")
    except (OSError, ValueError) as error:
        status.set(f"Config error: {error}")


def refresh_colors():
    for key, button in color_buttons.items():
        button.config(bg=colors[key], activebackground=colors[key])


def pick_color(key):
    chosen = colorchooser.askcolor(colors[key], parent=root)[1]
    if chosen:  # pure black is the transparent color of the overlay
        colors[key] = "#010101" if chosen == "#000000" else chosen
        refresh_colors()


# ---------- menu ----------
BG, PANEL, FG, ACCENT = "#10131a", "#1a1f2b", "#e8ecf4", "#2f81f7"
root.configure(bg=BG)
style = ttk.Style(root)
style.theme_use("clam")
style.configure(".", background=PANEL, foreground=FG, fieldbackground=BG, font=("Segoe UI", 10))
style.configure("TNotebook", background=BG, borderwidth=0)
style.configure("TNotebook.Tab", background=BG, padding=(14, 6))
style.map("TNotebook.Tab", background=[("selected", ACCENT)])
style.configure("TButton", background=BG, padding=4)
style.map("TButton", background=[("active", ACCENT)])
style.map("TCheckbutton", background=[("active", PANEL)])
style.configure("TCheckbutton", indicatorbackground=BG)
style.map("TCheckbutton", indicatorbackground=[("selected", ACCENT)])

tk.Label(root, text="AC TRAINER", bg=BG, fg=ACCENT,
         font=("Segoe UI", 14, "bold")).pack(pady=(8, 4))
notebook = ttk.Notebook(root)
notebook.pack(fill="both", expand=True, padx=8)


def add_tab(title):
    frame = ttk.Frame(notebook, padding=10)
    frame.columnconfigure(0, weight=1)
    notebook.add(frame, text=title)
    return frame


def add_bind_button(frame, row, key):
    button = ttk.Button(frame, width=14, command=lambda: start_bind(key))
    button.grid(row=row, column=1, sticky="e", pady=2)
    bind_buttons[key] = button


def add_features(frame, keys):
    for row, key in enumerate(keys):
        ttk.Checkbutton(frame, text=FEATURES[key][0], variable=options[key]).grid(
            row=row, column=0, sticky="w")
        add_bind_button(frame, row, key)
    return len(keys)


def add_slider(frame, row, label, variable, low, high):
    tk.Scale(frame, label=label, from_=low, to=high, orient="horizontal", variable=variable,
             bg=PANEL, fg=FG, troughcolor=BG, activebackground=ACCENT,
             highlightthickness=0).grid(row=row, column=0, columnspan=2, sticky="ew", pady=3)


aim_tab = add_tab("Aim")
row = add_features(aim_tab, ["aimbot", "triggerbot", "ignore_team", "always_aim", "through_walls"])
ttk.Label(aim_tab, text="Aim key (hold)").grid(row=row, column=0, sticky="w")
add_bind_button(aim_tab, row, "aim_key")
ttk.Label(aim_tab, text="Aim region").grid(row=row + 1, column=0, sticky="w")
ttk.Combobox(aim_tab, textvariable=region, values=list(AIM_REGIONS), state="readonly",
             width=12).grid(row=row + 1, column=1, sticky="e", pady=2)
add_slider(aim_tab, row + 2, "FOV (degrees)", fov, 5, 180)
add_slider(aim_tab, row + 3, "Smoothness (1 = instant)", smooth, 1, 20)

visual_tab = add_tab("Visuals")
row = add_features(visual_tab, ["esp", "show_team"])
for index, (key, (label, _)) in enumerate(COLOR_FIELDS.items()):
    ttk.Label(visual_tab, text=label).grid(row=row + index, column=0, sticky="w")
    color_buttons[key] = tk.Button(visual_tab, width=12, relief="flat",
                                   command=lambda k=key: pick_color(k))
    color_buttons[key].grid(row=row + index, column=1, sticky="e", pady=2)
refresh_colors()

player_tab = add_tab("Player")
row = add_features(player_tab, ["bhop", "no_recoil", "no_knockback", "fly", "freeze_health", "freeze_armor", "freeze_ammo"])
for index, (key, (label, default)) in enumerate(VALUE_FIELDS.items()):
    ttk.Label(player_tab, text=label).grid(row=row + index, column=0, sticky="w")
    ttk.Spinbox(player_tab, from_=1, to=9999, width=10, textvariable=values[key]).grid(
        row=row + index, column=1, sticky="e", pady=2)
ttk.Button(player_tab, text="Set once", command=lambda: set_once()).grid(
    row=row + len(VALUE_FIELDS), column=0, columnspan=2, sticky="ew", pady=6)

config_tab = add_tab("Config")
ttk.Label(config_tab, text="Config name (type a new one or pick)").grid(row=0, column=0, sticky="w")
config_box = ttk.Combobox(config_tab, textvariable=config_name, values=list_configs())
config_box.grid(row=1, column=0, sticky="ew", pady=4)
ttk.Button(config_tab, text="Save", command=save_config).grid(row=2, column=0, sticky="ew", pady=3)
ttk.Button(config_tab, text="Load", command=load_config).grid(row=3, column=0, sticky="ew", pady=3)
ttk.Button(config_tab, text="Delete", command=delete_config).grid(row=4, column=0, sticky="ew", pady=3)

tk.Label(root, textvariable=status, bg=BG, fg="#8b94a7").pack(pady=6)

# ---------- overlay ----------
overlay = tk.Toplevel(root)
overlay.overrideredirect(True)
overlay.attributes("-topmost", True)
overlay.attributes("-transparentcolor", "black")
canvas = tk.Canvas(overlay, bg="black", highlightthickness=0)
canvas.pack(fill="both", expand=True)
overlay.update()
hwnd = user32.GetParent(overlay.winfo_id())
user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) | 0x80000 | 0x20)


# ---------- helpers ----------
def is_down(vk):
    return bool(vk) and bool(user32.GetAsyncKeyState(vk) & 0x8000)


def game_focused():
    return user32.GetForegroundWindow() == game


def menu_window():
    return user32.GetParent(root.winfo_id())


def menu_focused():
    return user32.GetForegroundWindow() in (menu_window(), 0)


def focus_window(window):
    user32.keybd_event(0x12, 0, 0, 0)  # tapping ALT lets Windows change the focus
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(window)


def open_menu():
    root.deiconify()
    root.lift()
    root.update()
    focus_window(menu_window())  # the game releases the mouse when it loses focus
    user32.ClipCursor(None)
    user32.SetCursorPos(root.winfo_rootx() + root.winfo_width() // 2,
                        root.winfo_rooty() + root.winfo_height() // 2)


def close_menu():
    root.withdraw()
    focus_window(game)


def vec(address):
    return struct.unpack("3f", pm.read_bytes(address, 12))


def alive_bots():
    player_list = pm.read_uint(base + PLAYER_LIST)
    for i in range(1, pm.read_int(base + PLAYER_COUNT)):
        bot = pm.read_uint(player_list + i * 4)
        if bot and pm.read_int(bot + HEALTH) > 0:
            yield bot


def is_visible(bot):
    age = pm.read_int(base + FRAME_COUNTER) - pm.read_int(bot + LAST_VISIBLE)
    return age <= 3  # small margin for read delay


def world_to_screen(m, point, width, height):
    x, y, z = point
    cx = m[0]*x + m[4]*y + m[8]*z + m[12]
    cy = m[1]*x + m[5]*y + m[9]*z + m[13]
    cw = m[3]*x + m[7]*y + m[11]*z + m[15]
    if cw < 0.1:
        return None
    return width/2 * (1 + cx/cw), height/2 * (1 - cy/cw)


# ---------- features ----------
def aim_point(bot):
    head, feet = vec(bot + HEAD), vec(bot + FEET)
    part = AIM_REGIONS.get(region.get(), 1.0)
    return tuple(f + (h - f) * part for h, f in zip(head, feet))


def draw_esp():
    canvas.delete("all")
    if not options["esp"].get() or not (game_focused() or menu_focused()):
        return
    rect, corner = wintypes.RECT(), wintypes.POINT()
    user32.GetClientRect(game, ctypes.byref(rect))
    user32.ClientToScreen(game, ctypes.byref(corner))
    width, height = rect.right, rect.bottom
    overlay.geometry(f"{width}x{height}+{corner.x}+{corner.y}")

    matrix = struct.unpack("16f", pm.read_bytes(base + VIEW_MATRIX, 64))
    my_team = pm.read_int(pm.read_uint(base + LOCAL_PLAYER) + TEAM)
    for bot in alive_bots():
        friend = pm.read_int(bot + TEAM) == my_team
        if friend and not options["show_team"].get():
            continue
        head = world_to_screen(matrix, vec(bot + HEAD), width, height)
        feet = world_to_screen(matrix, vec(bot + FEET), width, height)
        if not head or not feet:
            continue
        box = feet[1] - head[1]
        kind = "team" if friend else "enemy"
        color = colors[kind + ("_visible" if is_visible(bot) else "_hidden")]
        canvas.create_rectangle(feet[0] - box/4, head[1], feet[0] + box/4, feet[1],
                                outline=color, width=2)
        health = max(0, min(pm.read_int(bot + HEALTH), 100))
        left = feet[0] - box/4 - 6
        ratio = health / 100
        bar_color = f"#{int(255 * (1 - ratio)):02x}{int(255 * ratio):02x}28"
        canvas.create_rectangle(left, head[1], left + 3, feet[1], fill="#303030", outline="")
        canvas.create_rectangle(left, feet[1] - box * ratio, left + 3, feet[1],
                                fill=bar_color, outline="")
        name = pm.read_string(bot + NAME, 16)
        canvas.create_text(feet[0], head[1] - 10, fill="white",
                           text=f"{name} {pm.read_int(bot + HEALTH)}")


def run_aimbot():
    if not options["aimbot"].get() or not game_focused():
        return
    if not options["always_aim"].get() and not is_down(binds["aim_key"]):
        return
    me = pm.read_uint(base + LOCAL_PLAYER)
    if pm.read_int(me + HEALTH) <= 0:
        return
    my_team = pm.read_int(me + TEAM)
    mx, my, mz = vec(me + HEAD)
    yaw, pitch = pm.read_float(me + YAW), pm.read_float(me + PITCH)

    best = None
    for bot in alive_bots():
        if options["ignore_team"].get() and pm.read_int(bot + TEAM) == my_team:
            continue
        if not options["through_walls"].get() and not is_visible(bot):
            continue
        x, y, z = aim_point(bot)
        dx, dy, dz = x - mx, y - my, z - mz
        delta_yaw = (math.degrees(math.atan2(dx, -dy)) - yaw + 180) % 360 - 180
        delta_pitch = math.degrees(math.atan2(dz, math.hypot(dx, dy))) - pitch
        distance = math.hypot(delta_yaw, delta_pitch)
        if distance <= fov.get() and (not best or distance < best[0]):
            best = (distance, delta_yaw, delta_pitch)

    if best:
        step = smooth.get()
        pm.write_float(me + YAW, (yaw + best[1] / step) % 360)
        pm.write_float(me + PITCH, pitch + best[2] / step)


def read_value(key):
    try:
        return max(1, min(int(values[key].get()), 9999))
    except ValueError:  # box is empty or being typed in
        return VALUE_FIELDS[key][1]


def write_values(health, armor, ammo):
    me = pm.read_uint(base + LOCAL_PLAYER)
    if pm.read_int(me + HEALTH) <= 0:
        return
    if health:
        pm.write_int(me + HEALTH, read_value("health"))
    if armor:
        pm.write_int(me + ARMOR, read_value("armor"))
    if ammo:  # changes the weapon you are holding
        weapon = pm.read_uint(me + CURRENT_WEAPON)
        pm.write_int(pm.read_uint(weapon + MAG_PTR), read_value("mag"))
        pm.write_int(pm.read_uint(weapon + RESERVE_PTR), read_value("reserve"))


def set_once():
    try:
        write_values(True, True, True)
        status.set("Values written")
    except Exception as error:
        status.set("Write failed, see terminal")
        print("Write error:", error)


def run_freeze():
    frozen = [options[k].get() for k in ("freeze_health", "freeze_armor", "freeze_ammo")]
    if any(frozen):
        write_values(*frozen)


def set_recoil_patch(enabled):
    address = base + RECOIL_CODE
    current = pm.read_bytes(address, 5)
    wanted = RECOIL_NOP if enabled else RECOIL_ORIGINAL
    if current == wanted:
        return
    if current not in (RECOIL_ORIGINAL, RECOIL_NOP):  # different game build
        options["no_recoil"].set(False)
        status.set("No recoil: wrong game version")
        return
    pm.write_bytes(address, wanted, len(wanted))


def run_no_recoil():
    set_recoil_patch(options["no_recoil"].get())


def set_fly(enabled):
    me = pm.read_uint(base + LOCAL_PLAYER)
    state = pm.read_uchar(me + STATE)
    if enabled and state == ALIVE:
        pm.write_uchar(me + STATE, EDITING)
    elif not enabled and state == EDITING:
        pm.write_uchar(me + STATE, ALIVE)


def run_fly():
    set_fly(options["fly"].get())


saved_recoil = {}  # original values, so they can be restored


def set_no_knockback(enabled):
    for gun in range(GUN_COUNT):
        address = base + GUNS + gun * GUN_SIZE + GUN_RECOIL
        if enabled:
            current = pm.read_short(address)
            if current != 0:
                saved_recoil[address] = current
                pm.write_short(address, 0)
        elif address in saved_recoil:
            pm.write_short(address, saved_recoil.pop(address))


def run_no_knockback():
    set_no_knockback(options["no_knockback"].get())


jump_sent = False


def run_bhop():
    global jump_sent
    if jump_sent:  # release first, press again on the next tick
        user32.keybd_event(VK_SPACE, 0x39, 2, 0)
        jump_sent = False
    elif options["bhop"].get() and space_held and game_focused():
        user32.keybd_event(VK_SPACE, 0x39, 0, 0)
        jump_sent = True


trigger_down = False


def crosshair_on_enemy():
    rect = wintypes.RECT()
    user32.GetClientRect(game, ctypes.byref(rect))
    width, height = rect.right, rect.bottom
    matrix = struct.unpack("16f", pm.read_bytes(base + VIEW_MATRIX, 64))
    me = pm.read_uint(base + LOCAL_PLAYER)
    if pm.read_int(me + HEALTH) <= 0:
        return False
    my_team = pm.read_int(me + TEAM)
    for bot in alive_bots():
        if options["ignore_team"].get() and pm.read_int(bot + TEAM) == my_team:
            continue
        if not is_visible(bot):
            continue
        head = world_to_screen(matrix, vec(bot + HEAD), width, height)
        feet = world_to_screen(matrix, vec(bot + FEET), width, height)
        if not head or not feet:
            continue
        box = feet[1] - head[1]
        if abs(width/2 - feet[0]) <= box/6 and head[1] <= height/2 <= feet[1]:
            return True
    return False


def run_triggerbot():
    global trigger_down
    if trigger_down:  # release first so single-shot weapons fire again
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        trigger_down = False
    elif options["triggerbot"].get() and game_focused() and crosshair_on_enemy():
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        trigger_down = True


# ---------- hotkeys ----------
keys_before = {}
binding_armed = False


def pressed_once(name, vk):
    now = is_down(vk)
    result = now and not keys_before.get(name, False)
    keys_before[name] = now
    return result


def handle_keys():
    global waiting_for, binding_armed
    if waiting_for:
        down = [vk for vk in range(1, 255) if is_down(vk)]
        if not down:
            binding_armed = True  # wait until the menu click is released
        elif binding_armed:
            binds[waiting_for] = 0 if VK_ESCAPE in down else down[0]
            keys_before[waiting_for] = True  # do not toggle right away
            waiting_for, binding_armed = None, False
            refresh_buttons()
            status.set("Bind updated (use Save config to keep it)")
        return

    for key in FEATURES:
        if pressed_once(key, binds[key]):
            options[key].set(not options[key].get())

    if pressed_once("menu", VK_INSERT):
        if root.state() == "normal" and not game_focused():
            close_menu()
        else:
            open_menu()
        overlay.deiconify()


def loop(task, delay):
    try:
        task()
        wait = delay
    except Exception as error:  # reads can fail in the main menu or while loading
        print("Read error:", error)
        wait = 1000
    root.after(wait, loop, task, delay)


refresh_buttons()

# keep the old single config.json as "default"
old_config = os.path.join(SCRIPT_DIR, "config.json")
if os.path.isfile(old_config) and not os.path.isfile(config_path("default")):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    os.replace(old_config, config_path("default"))
    config_box.config(values=list_configs())
if os.path.isfile(LAST_FILE):
    with open(LAST_FILE, encoding="utf-8") as file:
        config_name.set(file.read().strip())
load_config()
loop(draw_esp, 10)
loop(run_aimbot, 5)
loop(run_bhop, 15)
loop(run_triggerbot, 30)
loop(run_freeze, 50)
loop(run_no_recoil, 100)
loop(run_no_knockback, 200)
loop(run_fly, 100)
loop(handle_keys, 20)
root.mainloop()

for restore in (set_recoil_patch, set_no_knockback, set_fly):  # undo changes on exit
    try:
        restore(False)
    except Exception:
        pass  # the game is already closed