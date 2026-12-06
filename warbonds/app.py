"""War Bonds app window: bank, shop and delivery in one place.

usage (from the app folder):  python -m warbonds.app            (or pythonw -m warbonds.app for no console)
                              python -m warbonds.app --deliver  (start delivery right away)
"""
from __future__ import annotations

import argparse
import queue
import sqlite3
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

from . import bank, delivery, shop

REFRESH_MS = 5000          # re-read the profile and purchases (picks up rank-ups after a match)
LOG_LINES = 300
ALL = "All"

STATUS_ORDER = {"available": 0, "not enough bonds": 1, "needs": 2, "bought": 3, "owned (game)": 4, "hidden": 5}


def status_key(st: str) -> int:
    return STATUS_ORDER.get(st.split(" ")[0] if st.startswith(("needs", "hidden")) else st, 9)


class App:
    def __init__(self, root: tk.Tk, autostart: bool):
        self.root = root
        root.title("War Bonds")
        root.geometry("1060x860")
        root.minsize(820, 560)
        self.msgs: queue.Queue = queue.Queue()
        self.stop = threading.Event()
        self.worker: threading.Thread | None = None
        self.snapshot = None
        self.bal: bank.Balance | None = None
        self.items: dict[int, dict] = {}
        self.bought: set[int] = set()

        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Big.TLabel", font=("Segoe UI", 16, "bold"))
        style.configure("Sub.TLabel", foreground="#555")

        self._build_header()
        self._build_shop()
        self._build_delivery()

        self.refresh(force=True)
        self.root.after(200, self._drain)
        self.root.after(REFRESH_MS, self._tick)
        root.protocol("WM_DELETE_WINDOW", self.close)
        if autostart:
            self.start_delivery()

    # --- layout ---------------------------------------------------------------------------------
    def _build_header(self):
        f = ttk.Frame(self.root, padding=(12, 10, 12, 4))
        f.pack(fill="x")
        self.lbl_bonds = ttk.Label(f, text="", style="Big.TLabel")
        self.lbl_bonds.pack(anchor="w")
        self.lbl_profile = ttk.Label(f, text="", style="Sub.TLabel")
        self.lbl_profile.pack(anchor="w")
        self.lbl_ranks = ttk.Label(f, text="", style="Sub.TLabel")
        self.lbl_ranks.pack(anchor="w", pady=(2, 0))

    def _build_shop(self):
        bar = ttk.Frame(self.root, padding=(12, 6))
        bar.pack(fill="x")
        ttk.Label(bar, text="Class").pack(side="left")
        self.v_class = tk.StringVar(value=ALL)
        cb = ttk.Combobox(bar, textvariable=self.v_class, state="readonly", width=9,
                          values=[ALL] + [c.title() for c in bank.CLASSES] + ["Any"])
        cb.pack(side="left", padx=(4, 12))
        ttk.Label(bar, text="Slot").pack(side="left")
        self.v_slot = tk.StringVar(value=ALL)
        sb = ttk.Combobox(bar, textvariable=self.v_slot, state="readonly", width=9,
                          values=[ALL, "Primary", "Sidearm", "Melee", "Gadget", "Grenade", "Vehicle"])
        sb.pack(side="left", padx=(4, 12))
        ttk.Label(bar, text="Search").pack(side="left")
        self.v_search = tk.StringVar()
        ttk.Entry(bar, textvariable=self.v_search, width=22).pack(side="left", padx=(4, 12))
        self.v_owned = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="Show bought/owned", variable=self.v_owned).pack(side="left")
        self.v_hidden = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Show hidden", variable=self.v_hidden).pack(side="left", padx=(8, 0))
        for v in (self.v_class, self.v_slot, self.v_search, self.v_owned, self.v_hidden):
            v.trace_add("write", lambda *_: self.fill_table())

        mid = ttk.Frame(self.root, padding=(12, 0))
        mid.pack(fill="both", expand=True)
        cols = ("name", "class", "slot", "price", "rank", "status")
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", selectmode="browse")
        for c, text, w, anchor in (("name", "Item", 300, "w"), ("class", "Class", 80, "w"), ("slot", "Slot", 80, "w"),
                                   ("price", "War Bonds", 80, "e"), ("rank", "Class rank", 80, "e"),
                                   ("status", "Status", 220, "w")):
            self.tree.heading(c, text=text, command=lambda c=c: self.sort_by(c))
            self.tree.column(c, width=w, anchor=anchor, stretch=(c in ("name", "status")))
        sy = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sy.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sy.pack(side="left", fill="y")
        self.tree.tag_configure("available", foreground="#0a6b2a")
        self.tree.tag_configure("bought", foreground="#1b4fa0")
        self.tree.tag_configure("locked", foreground="#888")
        self.tree.bind("<Double-1>", lambda e: self.buy())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._update_buttons())
        self.sort_col, self.sort_rev = "status", False

        acts = ttk.Frame(self.root, padding=(12, 6))
        acts.pack(fill="x")
        self.btn_buy = ttk.Button(acts, text="Buy", command=self.buy)
        self.btn_buy.pack(side="left")
        self.btn_refund = ttk.Button(acts, text="Refund", command=self.refund)
        self.btn_refund.pack(side="left", padx=6)
        self.lbl_count = ttk.Label(acts, text="", style="Sub.TLabel")
        self.lbl_count.pack(side="right")

    def _build_delivery(self):
        f = ttk.LabelFrame(self.root, text="Delivery (switches your purchases on in the running game)", padding=8)
        f.pack(fill="x", padx=12, pady=(0, 10))
        top = ttk.Frame(f)
        top.pack(fill="x")
        self.btn_deliver = ttk.Button(top, text="Start delivery", command=self.toggle_delivery)
        self.btn_deliver.pack(side="left")
        self.dot = tk.Canvas(top, width=14, height=14, highlightthickness=0)
        self.dot.pack(side="left", padx=(10, 4))
        self.dot_id = self.dot.create_oval(2, 2, 12, 12, fill="#bbb", outline="")
        self.lbl_deliv = ttk.Label(top, text="Off")
        self.lbl_deliv.pack(side="left")
        self.log = tk.Text(f, height=5, wrap="none", font=("Consolas", 9), state="disabled",
                           background="#fafafa", relief="flat")
        self.log.pack(fill="x", pady=(6, 0))

    # --- data -----------------------------------------------------------------------------------
    def refresh(self, force: bool = False):
        try:
            bal = bank.balance()
            items = shop.load_items()
        except (FileNotFoundError, sqlite3.Error, shop.ShopError, LookupError, ValueError, OSError) as e:
            self.lbl_bonds.config(text="War Bonds unavailable")
            self.lbl_profile.config(text=f"Could not read your profile: {e}")
            return
        bought = {int(p["index"]) for p in bank.load_purchases() if p.get("identity") == bal.profile.identity}
        snap = (bal.profile.rank, tuple(sorted(bal.profile.class_scores.items())), bal.spent, tuple(sorted(bought)))
        if not force and snap == self.snapshot:
            return
        self.snapshot, self.bal, self.items, self.bought = snap, bal, items, bought
        p = bal.profile
        self.lbl_bonds.config(text=f"{bal.available:,} War Bonds")
        self.lbl_profile.config(text=f"{p.name}  ·  rank {p.rank}  ·  earned {bal.earned:,}, spent {bal.spent:,}"
                                     f"  ·  next rank-up: +{bank.bonds_for_rank(p.rank + 1)}")
        parts = []
        for c in bank.CLASSES:
            r, score = shop.class_rank(p, c), int(p.class_scores.get(c, 0))
            per = shop.SCORE_PER_CLASS_RANK.get(c)
            nxt = f" ({score:,}/{(r + 1) * per:,})" if per and r < shop.MAX_CLASS_RANK else ""
            parts.append(f"{c.title()} {r}{nxt}")
        self.lbl_ranks.config(text="Class ranks:  " + "   ".join(parts)
                              + ("" if shop.ENFORCE_CLASS_RANK else "   (gates off)"))
        self.fill_table()

    def fill_table(self):
        if not self.bal:
            return
        cls, slot, q = self.v_class.get().lower(), self.v_slot.get().lower(), self.v_search.get().strip().lower()
        rows = []
        for it in self.items.values():
            if cls != ALL.lower() and it["class"] != cls or slot != ALL.lower() and it["slot"] != slot:
                continue
            if q and q not in it["display_name"].lower() and q not in it["internal_name"].lower():
                continue
            st = shop.status(it, self.bal.profile, self.bought, self.bal.available)
            if st in ("bought", "owned (game)") and not self.v_owned.get():
                continue
            if st.startswith("hidden") and not self.v_hidden.get():
                continue
            rows.append((it, st))
        key = {
            "name": lambda r: r[0]["display_name"].lower(), "class": lambda r: (r[0]["class"], r[0]["display_name"]),
            "slot": lambda r: (r[0]["slot"], r[0]["display_name"]), "price": lambda r: (r[0]["price"], r[0]["display_name"]),
            "rank": lambda r: (r[0]["class_rank"], r[0]["display_name"]),
            "status": lambda r: (status_key(r[1]), r[0]["class"], r[0]["slot"], r[0]["display_name"]),
        }[self.sort_col]
        rows.sort(key=key, reverse=self.sort_rev)
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for it, st in rows:
            tag = "available" if st == "available" else "bought" if st == "bought" else "locked"
            self.tree.insert("", "end", iid=str(it["index"]), tags=(tag,), values=(
                it["display_name"], it["class"].title(), it["slot"].title(), it["price"],
                it["class_rank"] if it["class_rank"] else "-", st))
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])
            self.tree.see(sel[0])
        self.lbl_count.config(text=f"{len(rows)} item(s)")
        self._update_buttons()

    def sort_by(self, col: str):
        self.sort_rev = not self.sort_rev if self.sort_col == col else False
        self.sort_col = col
        self.fill_table()

    def selected(self) -> dict | None:
        sel = self.tree.selection()
        return self.items.get(int(sel[0])) if sel else None

    def _update_buttons(self):
        it = self.selected()
        st = shop.status(it, self.bal.profile, self.bought, self.bal.available) if it and self.bal else ""
        self.btn_buy.state(["!disabled"] if st == "available" else ["disabled"])
        self.btn_refund.state(["!disabled"] if st == "bought" else ["disabled"])

    # --- actions --------------------------------------------------------------------------------
    def buy(self):
        it = self.selected()
        if not it or not self.bal:
            return
        st = shop.status(it, self.bal.profile, self.bought, self.bal.available)
        if st != "available":
            messagebox.showinfo("War Bonds", f"{it['display_name']}: {st}.")
            return
        if not messagebox.askyesno("Buy", f"Buy {it['display_name']} for {it['price']} War Bonds?\n\n"
                                          f"You will have {self.bal.available - it['price']:,} left."):
            return
        try:
            shop.buy(it["index"])
        except (shop.ShopError, OSError, sqlite3.Error) as e:
            messagebox.showerror("Buy", str(e))
            return
        self.say(f"{time.strftime('%H:%M:%S')} bought {it['display_name']} ({it['price']} War Bonds)"
                 + ("" if self.running() else " - start delivery to get it in game"))
        self.refresh(force=True)

    def refund(self):
        it = self.selected()
        if not it:
            return
        note = ("\n\nIt stays usable until the game rebuilds your lists (next round or match)."
                if self.running() else "")
        if not messagebox.askyesno("Refund", f"Refund {it['display_name']} for {it['price']} War Bonds?{note}"):
            return
        try:
            shop.refund(it["index"])
        except (shop.ShopError, OSError, sqlite3.Error) as e:
            messagebox.showerror("Refund", str(e))
            return
        self.say(f"{time.strftime('%H:%M:%S')} refunded {it['display_name']}")
        self.refresh(force=True)

    # --- delivery -------------------------------------------------------------------------------
    def running(self) -> bool:
        return bool(self.worker and self.worker.is_alive())

    def toggle_delivery(self):
        self.stop_delivery() if self.running() else self.start_delivery()

    def start_delivery(self):
        if self.running():
            return
        self.stop = threading.Event()

        def run():
            try:
                delivery.watch(say=self.say, stop=self.stop,
                               on_status=lambda s, n: self.msgs.put(("status", (s, n))))
            except delivery.AlreadyRunning as e:
                self.say(f"Not started: {e}.")
            except Exception as e:  # keep the window alive; show what happened
                self.say(f"Delivery stopped by an error: {e!r}")
            finally:
                self.msgs.put(("stopped", None))

        self.worker = threading.Thread(target=run, name="delivery", daemon=True)
        self.worker.start()
        self.btn_deliver.config(text="Stop delivery")
        self._set_dot("#e0a800", "Starting…")

    def stop_delivery(self):
        self.stop.set()
        self.btn_deliver.config(text="Stopping…")
        self.btn_deliver.state(["disabled"])

    def _set_dot(self, color: str, text: str):
        self.dot.itemconfig(self.dot_id, fill=color)
        self.lbl_deliv.config(text=text)

    def say(self, line: str):
        self.msgs.put(("log", line))

    def _drain(self):
        try:
            while True:
                kind, val = self.msgs.get_nowait()
                if kind == "log":
                    self.log.config(state="normal")
                    self.log.insert("end", val + "\n")
                    extra = int(self.log.index("end-1c").split(".")[0]) - LOG_LINES
                    if extra > 0:
                        self.log.delete("1.0", f"{extra + 1}.0")
                    self.log.see("end")
                    self.log.config(state="disabled")
                elif kind == "status":
                    s, n = val
                    if s == "ok":
                        copies = max(0, n - 1)
                        self._set_dot("#1a9e3a" if copies >= 2 else "#e0a800",
                                      f"On - in game, your list + {copies} server cop{'y' if copies == 1 else 'ies'}")
                    elif s == "game not running":
                        self._set_dot("#e0a800", "On - waiting for the game")
                    elif s == "no purchases":
                        self._set_dot("#e0a800", "On - nothing bought yet")
                    elif "verified version" in s or "not found" in s:
                        self._set_dot("#c62828", "Paused - " + s.replace("waiting: ", ""))
                    else:
                        self._set_dot("#e0a800", "On - " + s)
                elif kind == "stopped":
                    self.btn_deliver.config(text="Start delivery")
                    self.btn_deliver.state(["!disabled"])
                    self._set_dot("#bbb", "Off")
        except queue.Empty:
            pass
        self.root.after(200, self._drain)

    def _tick(self):
        self.refresh()
        self.root.after(REFRESH_MS, self._tick)

    def close(self):
        if self.running():
            self.stop.set()
            self.worker.join(timeout=3)
        self.root.destroy()


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m warbonds.app")
    ap.add_argument("--deliver", action="store_true", help="start delivery when the window opens")
    a = ap.parse_args(argv[1:])
    try:
        ctypes_dpi()
    except Exception:
        pass
    root = tk.Tk()
    App(root, autostart=a.deliver)
    root.mainloop()
    return 0


def ctypes_dpi():
    """Sharp text on high-DPI screens."""
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
