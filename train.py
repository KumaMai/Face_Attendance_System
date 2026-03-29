"""
train.py  — ลงทะเบียนใบหน้า
  Tab 1: เทรนจากโฟลเดอร์ (หลายคนพร้อมกัน)
  Tab 2: ถ่ายจากกล้องต่อเนื่อง + ปุ่มปิดกล้องชัดเจน
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading
import time
import cv2
from PIL import Image, ImageTk
import os

from face_engine import FaceEngine

DARK   = "#0f1117"
CARD   = "#1a1d27"
BLUE   = "#4f8ef7"
GREEN  = "#22c55e"
YELLOW = "#f59e0b"
RED    = "#ef4444"
TEXT   = "#e2e8f0"
MUTED  = "#64748b"
CAM_W, CAM_H = 520, 300


class TrainApp(tk.Toplevel):
    def __init__(self, master=None, engine: FaceEngine = None):
        super().__init__(master)
        self.engine = engine or FaceEngine()
        self.title("🎓 ลงทะเบียนใบหน้า")
        self.geometry("920x660")
        self.minsize(700, 520)
        self.resizable(True, True)
        self.configure(bg=DARK)

        # เพิ่มปุ่ม minimize/maximize (เหมือนหน้าต่างปกติ)
        self.attributes("-toolwindow", False)

        # ผูก TrainApp กับ parent — ทำให้อยู่เหนือ parent เสมอ
        if master:
            self.transient(master)
        self.lift()
        self.focus_force()

        self._cap           = None
        self._cam_running   = False
        self._auto_capture  = False
        self._capture_count = 0
        self._after_id      = None
        self._last_frame    = None
        self._last_auto_t   = 0.0

        self._build_ui()
        self._refresh_list()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        hdr = tk.Frame(self, bg=DARK)
        hdr.pack(fill="x", padx=20, pady=(16, 0))
        tk.Label(hdr, text="ลงทะเบียนใบหน้า",
                 font=("Segoe UI", 18, "bold"), bg=DARK, fg=TEXT).pack(side="left")
        tk.Label(hdr, text="Face Enrollment",
                 font=("Segoe UI", 10), bg=DARK, fg=MUTED).pack(side="left", padx=10)
        tk.Frame(self, bg="#2d3148", height=1).pack(fill="x", padx=20, pady=10)

        body = tk.Frame(self, bg=DARK)
        body.pack(fill="both", expand=True, padx=20)

        left = tk.Frame(body, bg=DARK)
        left.pack(side="left", fill="both", expand=True)

        right = tk.Frame(body, bg=DARK, width=260)
        right.pack(side="right", fill="y", padx=(16, 0))
        right.pack_propagate(False)

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TNotebook", background=DARK, borderwidth=0)
        style.configure("TNotebook.Tab", background=CARD, foreground=MUTED,
                        padding=[14, 6], font=("Segoe UI", 10))
        style.map("TNotebook.Tab",
                  background=[("selected", BLUE)],
                  foreground=[("selected", "white")])
        style.configure("TProgressbar", background=GREEN, troughcolor=CARD, thickness=6)

        nb = ttk.Notebook(left)
        nb.pack(fill="both", expand=True)

        self._build_tab_folder(nb)
        self._build_tab_camera(nb)

        # Right panel
        tk.Label(right, text="รายชื่อที่ลงทะเบียน",
                 font=("Segoe UI", 11, "bold"), bg=DARK, fg=TEXT
                 ).pack(anchor="w", pady=(0, 8))
        lf = tk.Frame(right, bg=CARD)
        lf.pack(fill="both", expand=True)
        sb = tk.Scrollbar(lf, bg=DARK)
        sb.pack(side="right", fill="y")
        self.name_list = tk.Listbox(lf, bg=CARD, fg=TEXT,
                                     font=("Segoe UI", 10),
                                     selectbackground=BLUE,
                                     relief="flat", bd=0,
                                     yscrollcommand=sb.set)
        self.name_list.pack(fill="both", expand=True, padx=4, pady=4)
        sb.config(command=self.name_list.yview)
        self.count_label = tk.Label(right, text="0 คน", bg=DARK, fg=MUTED,
                                     font=("Segoe UI", 9))
        self.count_label.pack(anchor="w", pady=4)
        tk.Button(right, text="🗑  ลบที่เลือก", command=self._delete_selected,
                  bg=RED, fg="white", font=("Segoe UI", 9, "bold"),
                  relief="flat", padx=10, pady=5, cursor="hand2").pack(fill="x")

    def _build_tab_folder(self, nb):
        tab = tk.Frame(nb, bg=DARK)
        nb.add(tab, text="  📁 เทรนจากโฟลเดอร์  ")
        tk.Label(tab, bg=DARK, fg=MUTED, font=("Segoe UI", 9),
                 text="โครงสร้าง:  dataset/  →  ชื่อคน/  →  รูปภาพ.jpg"
                 ).pack(anchor="w", pady=(14, 4))
        pf = tk.Frame(tab, bg=DARK)
        pf.pack(fill="x", pady=4)
        self.folder_var = tk.StringVar()
        tk.Entry(pf, textvariable=self.folder_var,
                 font=("Segoe UI", 10), bg=CARD, fg=TEXT,
                 insertbackground=TEXT, relief="flat", bd=0
                 ).pack(side="left", fill="x", expand=True, ipady=8, padx=(0, 8))
        tk.Button(pf, text="เลือกโฟลเดอร์", command=self._browse_folder,
                  bg=BLUE, fg="white", font=("Segoe UI", 9, "bold"),
                  relief="flat", padx=12, pady=6, cursor="hand2"
                  ).pack(side="right")
        self.log_text = tk.Text(tab, height=14, bg=CARD, fg=TEXT,
                                font=("Consolas", 9), relief="flat",
                                state="disabled", wrap="word")
        self.log_text.pack(fill="both", expand=True, pady=(10, 0))
        self.prog_bar = ttk.Progressbar(tab, mode="determinate")
        self.prog_bar.pack(fill="x", pady=8)
        tk.Button(tab, text="▶  เริ่มเทรน", command=self._start_train,
                  bg=GREEN, fg="white", font=("Segoe UI", 11, "bold"),
                  relief="flat", padx=20, pady=8, cursor="hand2").pack()

    def _build_tab_camera(self, nb):
        tab = tk.Frame(nb, bg=DARK)
        nb.add(tab, text="  📷 ถ่ายจากกล้อง  ")

        # grid layout: row0=ชื่อ, row1=กล้อง(ยืด), row2=ปุ่ม, row3=status
        tab.rowconfigure(0, weight=0)
        tab.rowconfigure(1, weight=1)   # กล้องยืด
        tab.rowconfigure(2, weight=0)
        tab.rowconfigure(3, weight=0)
        tab.columnconfigure(0, weight=1)

        # row 0 — ชื่อ
        nf = tk.Frame(tab, bg=DARK)
        nf.grid(row=0, column=0, sticky="ew", padx=10, pady=(12, 6))
        tk.Label(nf, text="ชื่อ-นามสกุล:", bg=DARK, fg=TEXT,
                 font=("Segoe UI", 10)).pack(side="left")
        self.cam_name_var = tk.StringVar()
        tk.Entry(nf, textvariable=self.cam_name_var,
                 font=("Segoe UI", 11), bg=CARD, fg=TEXT,
                 insertbackground=TEXT, relief="flat", bd=0
                 ).pack(side="left", fill="x", expand=True, ipady=7, padx=8)

        # row 1 — กล้องยืดเต็มพื้นที่
        self.cam_label = tk.Label(tab, bg="#000000",
                                   text="กดปุ่ม  📷 เปิดกล้อง  เพื่อเริ่ม",
                                   fg=MUTED, font=("Segoe UI", 11))
        self.cam_label.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 6))

        # row 2 — ปุ่มควบคุม
        ctrl = tk.Frame(tab, bg=DARK)
        ctrl.grid(row=2, column=0, pady=6)

        self.btn_open = tk.Button(ctrl, text="📷 เปิดกล้อง",
                                   command=self._start_camera,
                                   bg=BLUE, fg="white",
                                   font=("Segoe UI", 10, "bold"),
                                   relief="flat", padx=12, pady=7, cursor="hand2")
        self.btn_open.pack(side="left", padx=4)

        self.btn_record = tk.Button(ctrl, text="🎥 เริ่มถ่าย",
                                     command=self._toggle_record,
                                     bg=GREEN, fg="white",
                                     font=("Segoe UI", 10, "bold"),
                                     relief="flat", padx=12, pady=7,
                                     state="disabled", cursor="hand2")
        self.btn_record.pack(side="left", padx=4)

        self.btn_save = tk.Button(ctrl, text="✅ บันทึก",
                                   command=self._finish_capture,
                                   bg=YELLOW, fg="#0f1117",
                                   font=("Segoe UI", 10, "bold"),
                                   relief="flat", padx=12, pady=7,
                                   state="disabled", cursor="hand2")
        self.btn_save.pack(side="left", padx=4)

        self.btn_close_cam = tk.Button(ctrl, text="⏹ ปิดกล้อง",
                                        command=self._stop_camera,
                                        bg=RED, fg="white",
                                        font=("Segoe UI", 10, "bold"),
                                        relief="flat", padx=12, pady=7,
                                        state="disabled", cursor="hand2")
        self.btn_close_cam.pack(side="left", padx=4)

        # row 3 — status
        self.cam_status = tk.Label(
            tab,
            text="① กรอกชื่อ  →  ② เปิดกล้อง  →  ③ กด 🎥 เริ่มถ่าย  →  ④ กด ✅ บันทึก",
            bg=DARK, fg=MUTED, font=("Segoe UI", 9))
        self.cam_status.grid(row=3, column=0, pady=(0, 8))

    # ─── Tab 1 ────────────────────────────────────────────────────────── #
    def _browse_folder(self):
        d = filedialog.askdirectory(title="เลือกโฟลเดอร์ dataset")
        if d:
            self.folder_var.set(d)

    def _start_train(self):
        folder = self.folder_var.get()
        if not folder or not os.path.isdir(folder):
            messagebox.showwarning("แจ้งเตือน", "กรุณาเลือกโฟลเดอร์ก่อน",
                                    parent=self)
            self.lift()
            self.focus_force()
            return
        self._log_clear()
        self._log("🚀 เริ่มเทรน...\n")
        threading.Thread(target=self._train_thread, args=(folder,), daemon=True).start()

    def _train_thread(self, folder):
        def cb(done, total, name, count):
            pct = done / total * 100
            self.after(0, lambda p=pct: self.prog_bar.config(value=p))
            msg = f"✓ {name}: {count} รูป\n" if count else f"⚠ {name}: ไม่พบใบหน้า\n"
            self.after(0, lambda m=msg: self._log(m))
        try:
            res   = self.engine.train_from_folder(folder, progress_cb=cb)
            total = sum(res.values())
            self.after(0, lambda: self._log(f"\n✅ เทรนเสร็จ! {len(res)} คน / {total} รูป\n"))
            self.after(0, self._refresh_list)
        except Exception as e:
            self.after(0, lambda: self._log(f"\n✗ ข้อผิดพลาด: {e}\n"))

    def _log(self, text):
        self.log_text.config(state="normal")
        self.log_text.insert("end", text)
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    def _log_clear(self):
        self.log_text.config(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.config(state="disabled")

    # ─── Tab 2 ────────────────────────────────────────────────────────── #
    def _start_camera(self):
        if self._cam_running:
            return
        self._cap = cv2.VideoCapture(0)
        if not self._cap.isOpened():
            messagebox.showerror("ข้อผิดพลาด", "ไม่พบกล้อง", parent=self)
            self.lift()
            self.focus_force()
            return
        self._cam_running   = True
        self._auto_capture  = False
        self._capture_count = 0
        self.btn_open.config(state="disabled")
        self.btn_record.config(state="normal", text="🎥 เริ่มถ่าย", bg=GREEN)
        self.btn_save.config(state="disabled")
        self.btn_close_cam.config(state="normal")
        self._set_status("กด  🎥 เริ่มถ่าย  แล้วหันหน้าหลายมุม  กด ⏸ หยุด  แล้วกด ✅ บันทึก", MUTED)
        self._poll_cam()

    def _poll_cam(self):
        if not self._cam_running:
            return
        ret, frame = self._cap.read()
        if ret:
            frame = cv2.flip(frame, 1)
            faces = self.engine.detect_faces(frame)
            # วาดกรอบสีส้มรอบใบหน้าที่ตรวจพบ (ไม่แสดงชื่อ ใช้ cv2 ได้ปกติ)
            for face in faces:
                x, y, w, h = face[:4].astype(int)
                cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 165, 255), 2)
            self._last_frame = frame

            # resize ตามขนาด widget จริง คงสัดส่วน
            w_lbl = max(self.cam_label.winfo_width(),  100)
            h_lbl = max(self.cam_label.winfo_height(), 100)
            fh, fw = frame.shape[:2]
            scale  = min(w_lbl / fw, h_lbl / fh)
            nw, nh = int(fw * scale), int(fh * scale)

            rgb   = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            photo = ImageTk.PhotoImage(Image.fromarray(rgb).resize((nw, nh)))
            self.cam_label.config(image=photo, text="")
            self.cam_label.image = photo

            if self._auto_capture and len(faces) > 0:
                now = time.time()
                if now - self._last_auto_t >= 0.5:
                    self._last_auto_t = now
                    self._save_silent()

        self._after_id = self.after(33, self._poll_cam)

    def _save_silent(self):
        name = self.cam_name_var.get().strip()
        if not name or self._last_frame is None:
            return
        if self.engine.add_face_from_camera(name, self._last_frame):
            self._capture_count += 1
            self._set_status(
                f"🎥 บันทึกไปแล้ว {self._capture_count} รูป — หันหน้าหลายมุม — กด ⏸ เมื่อพอ",
                GREEN)

    def _toggle_record(self):
        name = self.cam_name_var.get().strip()
        if not name:
            messagebox.showwarning("แจ้งเตือน", "กรุณากรอกชื่อก่อน",
                                    parent=self)
            self.lift()
            self.focus_force()
            return
        if not self._auto_capture:
            self._auto_capture = True
            self._last_auto_t  = 0.0
            self.btn_record.config(text="⏸ หยุดถ่าย", bg=RED)
            self.btn_save.config(state="disabled")
            self._set_status(
                f"🎥 กำลังถ่าย '{name}' — หันหน้าซ้าย/ขวา/ก้ม/เงย — กด ⏸ เมื่อพอแล้ว",
                YELLOW)
        else:
            self._auto_capture = False
            self.btn_record.config(text="🎥 ถ่ายเพิ่ม", bg=GREEN)
            self.btn_save.config(state="normal")
            self._set_status(
                f"⏸ หยุดแล้ว — ได้ {self._capture_count} รูป  →  กด ✅ บันทึก  หรือ 🎥 ถ่ายเพิ่ม",
                BLUE)

    def _finish_capture(self):
        name = self.cam_name_var.get().strip()
        if self._capture_count == 0:
            messagebox.showwarning("แจ้งเตือน",
                "ยังไม่มีรูปที่บันทึก\nกด 🎥 เริ่มถ่าย แล้วหันหน้าให้กล้องตรวจเจอก่อน",
                parent=self)
            self.lift()
            self.focus_force()
            return
        cnt = self._capture_count
        self._stop_camera()
        self._set_status(
            f"✅ บันทึก '{name}' เรียบร้อย {cnt} รูป — พร้อมลงทะเบียนคนต่อไป",
            GREEN)
        self._refresh_list()
        self.cam_name_var.set("")

    def _stop_camera(self):
        self._auto_capture  = False
        self._cam_running   = False
        self._capture_count = 0
        if self._after_id:
            self.after_cancel(self._after_id)
            self._after_id = None
        if self._cap:
            self._cap.release()
            self._cap = None
        self.btn_open.config(state="normal")
        self.btn_record.config(state="disabled", text="🎥 เริ่มถ่าย", bg=GREEN)
        self.btn_save.config(state="disabled")
        self.btn_close_cam.config(state="disabled")
        self.cam_label.config(image="",
                               text="กดปุ่ม  📷 เปิดกล้อง  เพื่อเริ่ม",
                               fg=MUTED)
        self.cam_label.image = None

    def _set_status(self, text, color):
        self.cam_status.config(text=text, fg=color)

    # ─── รายชื่อ ────────────────────────────────────────────────────── #
    def _refresh_list(self):
        names = self.engine.get_registered_names()
        self.name_list.delete(0, "end")
        for n in names:
            self.name_list.insert("end", f"  {n}")
        self.count_label.config(text=f"{len(names)} คนที่ลงทะเบียนแล้ว")

    def _delete_selected(self):
        sel = self.name_list.curselection()
        if not sel:
            return
        name = self.name_list.get(sel[0]).strip()
        if messagebox.askyesno("ยืนยัน", f"ลบ '{name}' ออกจากระบบ?", parent=self):
            self.engine.remove_person(name)
            self._refresh_list()
        self.lift()
        self.focus_force()

    def _on_close(self):
        self._stop_camera()
        self.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    root.withdraw()
    TrainApp(master=root)
    root.mainloop()