from __future__ import annotations

from pathlib import Path
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

from compare.comparator import (
    CompareError,
    DiffResult,
    compare_local_files,
    compare_local_with_github,
    generate_html_diff,
)


class CompareApp:
    """İki Python dosyasını (Lokal ↔ GitHub veya Lokal ↔ Lokal) karşılaştıran Tkinter arayüzü."""

    def __init__(
        self,
        root: tk.Tk,
        *,
        initial_local: str = "",
        initial_remote: str = "",
        initial_mode: str = "github",
    ) -> None:
        self.root = root
        self.root.title("Python Dosya Karşılaştırıcı")
        self.root.geometry("1100x720")
        self.root.minsize(840, 540)

        self._last_result: DiffResult | None = None
        self._is_running = False
        self._syncing_scroll = False

        self.mode_var = tk.StringVar(
            value="local" if initial_mode == "local" else "github"
        )
        self.file_a_var = tk.StringVar(value=initial_local)
        self.file_b_var = tk.StringVar(
            value=initial_remote if initial_mode == "local" else ""
        )
        self.github_url_var = tk.StringVar(
            value=initial_remote if initial_mode != "local" else ""
        )
        self.ignore_ws_var = tk.BooleanVar(value=False)

        self._configure_style()
        self._build_ui()
        self._update_mode_ui()

    def _configure_style(self) -> None:
        style = ttk.Style(self.root)
        available = style.theme_names()
        if "vista" in available:
            style.theme_use("vista")
        elif "clam" in available:
            style.theme_use("clam")

        style.configure("Title.TLabel", font=("Segoe UI", 12, "bold"))
        style.configure("Hint.TLabel", font=("Segoe UI", 8), foreground="#57606a")
        style.configure("PaneHeader.TLabel", font=("Segoe UI", 9, "bold"))

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, padding=12)
        container.pack(fill=tk.BOTH, expand=True)

        # Üst başlık + mod seçimi
        header_frame = ttk.Frame(container)
        header_frame.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(
            header_frame,
            text="Python (.py) Dosya Karşılaştırıcı",
            style="Title.TLabel",
        ).pack(side=tk.LEFT)

        mode_frame = ttk.Frame(header_frame)
        mode_frame.pack(side=tk.RIGHT)
        ttk.Label(mode_frame, text="Mod:").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Radiobutton(
            mode_frame,
            text="Lokal ↔ GitHub",
            value="github",
            variable=self.mode_var,
            command=self._update_mode_ui,
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Radiobutton(
            mode_frame,
            text="Lokal ↔ Lokal",
            value="local",
            variable=self.mode_var,
            command=self._update_mode_ui,
        ).pack(side=tk.LEFT)

        # Kaynak giriş alanları
        input_frame = ttk.LabelFrame(container, text="Kaynaklar", padding=10)
        input_frame.pack(fill=tk.X, pady=(0, 8))
        input_frame.columnconfigure(1, weight=1)

        self.file_a_label = ttk.Label(input_frame, text="Lokal Dosya (.py):")
        self.file_a_label.grid(row=0, column=0, sticky=tk.W, padx=(0, 8), pady=4)

        self.file_a_entry = ttk.Entry(input_frame, textvariable=self.file_a_var)
        self.file_a_entry.grid(row=0, column=1, sticky=tk.EW, pady=4)
        self.file_a_entry.bind("<Return>", lambda _e: self.start_compare())

        ttk.Button(
            input_frame,
            text="Gözat...",
            command=lambda: self._browse_file(self.file_a_var),
            width=11,
        ).grid(row=0, column=2, padx=(8, 0), pady=4)

        # İkinci satır: GitHub URL alanı
        self.github_label = ttk.Label(input_frame, text="GitHub URL:")
        self.github_entry = ttk.Entry(input_frame, textvariable=self.github_url_var)
        self.github_entry.bind("<Return>", lambda _e: self.start_compare())
        self.github_hint = ttk.Label(
            input_frame,
            text="raw.githubusercontent.com veya normal github.com/.../blob/... bağlantısı girebilirsiniz.",
            style="Hint.TLabel",
        )

        # İkinci satır (alternatif): İkinci lokal dosya alanı
        self.file_b_label = ttk.Label(input_frame, text="Dosya 2 (.py):")
        self.file_b_entry = ttk.Entry(input_frame, textvariable=self.file_b_var)
        self.file_b_entry.bind("<Return>", lambda _e: self.start_compare())
        self.file_b_btn = ttk.Button(
            input_frame,
            text="Gözat...",
            command=lambda: self._browse_file(self.file_b_var),
            width=11,
        )

        # Aksiyon çubuğu
        action_frame = ttk.Frame(container)
        action_frame.pack(fill=tk.X, pady=(0, 8))

        self.compare_btn = ttk.Button(
            action_frame,
            text="Karşılaştır",
            command=self.start_compare,
            width=14,
        )
        self.compare_btn.pack(side=tk.LEFT)

        ttk.Checkbutton(
            action_frame,
            text="Satır başı/sonu boşlukları yok say",
            variable=self.ignore_ws_var,
        ).pack(side=tk.LEFT, padx=(12, 0))

        self.progress = ttk.Progressbar(action_frame, mode="indeterminate", length=110)

        self.clear_btn = ttk.Button(
            action_frame,
            text="Temizle",
            command=self.clear_output,
        )
        self.clear_btn.pack(side=tk.RIGHT)

        self.html_btn = ttk.Button(
            action_frame,
            text="HTML Rapor Aç",
            command=self.open_html_report,
            state=tk.DISABLED,
        )
        self.html_btn.pack(side=tk.RIGHT, padx=(0, 6))

        self.copy_btn = ttk.Button(
            action_frame,
            text="Diff Kopyala",
            command=self.copy_diff,
            state=tk.DISABLED,
        )
        self.copy_btn.pack(side=tk.RIGHT, padx=(0, 6))

        # Durum şeridi
        self.status_frame = tk.Frame(
            container,
            bg="#f0f2f5",
            highlightbackground="#d0d7de",
            highlightthickness=1,
            padx=10,
            pady=6,
        )
        self.status_frame.pack(fill=tk.X, pady=(0, 8))

        self.status_label = tk.Label(
            self.status_frame,
            text="Karşılaştırmak için dosya ve kaynak seçin.",
            bg="#f0f2f5",
            fg="#24292f",
            font=("Segoe UI", 9, "bold"),
            anchor=tk.W,
            justify=tk.LEFT,
        )
        self.status_label.pack(fill=tk.X)

        # Sekmeli Diff görünümü
        self.notebook = ttk.Notebook(container)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self._build_unified_tab()
        self._build_side_by_side_tab()

    def _build_unified_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=4)
        self.notebook.add(tab, text="Unified Diff")

        tab.rowconfigure(0, weight=1)
        tab.columnconfigure(0, weight=1)

        self.unified_text = tk.Text(
            tab,
            wrap=tk.NONE,
            font=("Consolas", 10),
            state=tk.DISABLED,
            bg="#ffffff",
            fg="#24292f",
            borderwidth=1,
            relief=tk.SOLID,
        )
        v_scroll = ttk.Scrollbar(tab, orient=tk.VERTICAL, command=self.unified_text.yview)
        h_scroll = ttk.Scrollbar(tab, orient=tk.HORIZONTAL, command=self.unified_text.xview)
        self.unified_text.configure(
            yscrollcommand=v_scroll.set,
            xscrollcommand=h_scroll.set,
        )

        self.unified_text.grid(row=0, column=0, sticky=tk.NSEW)
        v_scroll.grid(row=0, column=1, sticky=tk.NS)
        h_scroll.grid(row=1, column=0, sticky=tk.EW)

        self.unified_text.tag_configure("added", background="#e6ffec", foreground="#116329")
        self.unified_text.tag_configure("removed", background="#ffebe9", foreground="#82071e")
        self.unified_text.tag_configure(
            "hunk", background="#ddf4ff", foreground="#0550ae", font=("Consolas", 10, "bold")
        )
        self.unified_text.tag_configure(
            "header", background="#f6f8fa", foreground="#24292f", font=("Consolas", 10, "bold")
        )
        self.unified_text.tag_configure("context", foreground="#24292f")
        self.unified_text.tag_configure(
            "info", foreground="#57606a", font=("Segoe UI", 10, "italic")
        )

    def _build_side_by_side_tab(self) -> None:
        tab = ttk.Frame(self.notebook, padding=4)
        self.notebook.add(tab, text="Yan Yana (Side-by-Side)")

        tab.rowconfigure(1, weight=1)
        tab.columnconfigure(0, weight=1)
        tab.columnconfigure(1, weight=1)

        self.left_header = ttk.Label(tab, text="Kaynak A", style="PaneHeader.TLabel")
        self.left_header.grid(row=0, column=0, sticky=tk.W, padx=4, pady=(0, 4))

        self.right_header = ttk.Label(tab, text="Kaynak B", style="PaneHeader.TLabel")
        self.right_header.grid(row=0, column=1, sticky=tk.W, padx=4, pady=(0, 4))

        self.left_text = tk.Text(
            tab,
            wrap=tk.NONE,
            font=("Consolas", 10),
            state=tk.DISABLED,
            bg="#ffffff",
            fg="#24292f",
            borderwidth=1,
            relief=tk.SOLID,
        )
        self.right_text = tk.Text(
            tab,
            wrap=tk.NONE,
            font=("Consolas", 10),
            state=tk.DISABLED,
            bg="#ffffff",
            fg="#24292f",
            borderwidth=1,
            relief=tk.SOLID,
        )

        self.sbs_vscroll = ttk.Scrollbar(tab, orient=tk.VERTICAL, command=self._on_sbs_vscroll)
        left_hscroll = ttk.Scrollbar(tab, orient=tk.HORIZONTAL, command=self.left_text.xview)
        right_hscroll = ttk.Scrollbar(tab, orient=tk.HORIZONTAL, command=self.right_text.xview)

        self.left_text.configure(
            yscrollcommand=self._on_left_yview,
            xscrollcommand=left_hscroll.set,
        )
        self.right_text.configure(
            yscrollcommand=self._on_right_yview,
            xscrollcommand=right_hscroll.set,
        )

        self.left_text.grid(row=1, column=0, sticky=tk.NSEW, padx=(0, 2))
        self.right_text.grid(row=1, column=1, sticky=tk.NSEW, padx=(2, 0))
        self.sbs_vscroll.grid(row=1, column=2, sticky=tk.NS)
        left_hscroll.grid(row=2, column=0, sticky=tk.EW, padx=(0, 2))
        right_hscroll.grid(row=2, column=1, sticky=tk.EW, padx=(2, 0))

        for widget in (self.left_text, self.right_text):
            widget.tag_configure("equal", background="#ffffff", foreground="#24292f")
            widget.tag_configure("delete", background="#ffebe9", foreground="#82071e")
            widget.tag_configure("insert", background="#e6ffec", foreground="#116329")
            widget.tag_configure("replace", background="#fff8c5", foreground="#4d2d00")
            widget.tag_configure("empty", background="#f6f8fa", foreground="#8c959f")
            widget.tag_configure("lineno", foreground="#6e7781")
            widget.bind("<MouseWheel>", self._on_sbs_mousewheel)

    def _on_sbs_vscroll(self, *args: str) -> None:
        self.left_text.yview(*args)
        self.right_text.yview(*args)

    def _on_left_yview(self, first: str, last: str) -> None:
        self.sbs_vscroll.set(first, last)
        if not self._syncing_scroll:
            self._syncing_scroll = True
            try:
                self.right_text.yview_moveto(first)
            finally:
                self._syncing_scroll = False

    def _on_right_yview(self, first: str, last: str) -> None:
        self.sbs_vscroll.set(first, last)
        if not self._syncing_scroll:
            self._syncing_scroll = True
            try:
                self.left_text.yview_moveto(first)
            finally:
                self._syncing_scroll = False

    def _on_sbs_mousewheel(self, event: tk.Event) -> str:
        delta = int(-1 * (event.delta / 120))
        self.left_text.yview_scroll(delta, "units")
        self.right_text.yview_scroll(delta, "units")
        return "break"

    def _update_mode_ui(self) -> None:
        mode = self.mode_var.get()
        if mode == "github":
            self.file_a_label.configure(text="Lokal Dosya (.py):")
            self.file_b_label.grid_forget()
            self.file_b_entry.grid_forget()
            self.file_b_btn.grid_forget()

            self.github_label.grid(row=1, column=0, sticky=tk.W, padx=(0, 8), pady=4)
            self.github_entry.grid(row=1, column=1, columnspan=2, sticky=tk.EW, pady=4)
            self.github_hint.grid(row=2, column=1, columnspan=2, sticky=tk.W, pady=(0, 2))
        else:
            self.file_a_label.configure(text="Dosya 1 (.py):")
            self.github_label.grid_forget()
            self.github_entry.grid_forget()
            self.github_hint.grid_forget()

            self.file_b_label.grid(row=1, column=0, sticky=tk.W, padx=(0, 8), pady=4)
            self.file_b_entry.grid(row=1, column=1, sticky=tk.EW, pady=4)
            self.file_b_btn.grid(row=1, column=2, padx=(8, 0), pady=4)

    def _browse_file(self, target_var: tk.StringVar) -> None:
        current = target_var.get().strip()
        initial_dir = str(Path(current).parent) if current and Path(current).parent.exists() else None
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="Python dosyası seçin",
            initialdir=initial_dir,
            filetypes=[("Python Dosyaları", "*.py"), ("Tüm Dosyalar", "*.*")],
        )
        if selected:
            target_var.set(selected)

    def _set_status(self, message: str, kind: str = "neutral") -> None:
        palettes = {
            "neutral": ("#f0f2f5", "#24292f", "#d0d7de"),
            "loading": ("#ddf4ff", "#0550ae", "#54aeff"),
            "identical": ("#e8f5e9", "#1b5e20", "#81c784"),
            "diff": ("#fff8e1", "#7a4400", "#ffd54f"),
            "error": ("#ffebee", "#b71c1c", "#ef9a9a"),
        }
        bg, fg, border = palettes.get(kind, palettes["neutral"])
        self.status_frame.configure(bg=bg, highlightbackground=border)
        self.status_label.configure(text=message, bg=bg, fg=fg)

    def _set_running(self, running: bool) -> None:
        self._is_running = running
        self.compare_btn.configure(state=tk.DISABLED if running else tk.NORMAL)
        if running:
            self.progress.pack(side=tk.LEFT, padx=(12, 0))
            self.progress.start(12)
        else:
            self.progress.stop()
            self.progress.pack_forget()

    def start_compare(self) -> None:
        if self._is_running:
            return

        mode = self.mode_var.get()
        file_a = self.file_a_var.get().strip()
        ignore_ws = self.ignore_ws_var.get()

        if not file_a:
            self._set_status("Hata: Lütfen önce bir lokal .py dosyası seçin.", "error")
            return

        if mode == "github":
            github_url = self.github_url_var.get().strip()
            if not github_url:
                self._set_status("Hata: Lütfen bir GitHub dosya URL'si girin.", "error")
                return
            self._set_status("GitHub dosyası indiriliyor ve karşılaştırılıyor...", "loading")
            worker_args = ("github", file_a, github_url, ignore_ws)
        else:
            file_b = self.file_b_var.get().strip()
            if not file_b:
                self._set_status("Hata: Lütfen ikinci lokal .py dosyasını seçin.", "error")
                return
            self._set_status("Dosyalar karşılaştırılıyor...", "loading")
            worker_args = ("local", file_a, file_b, ignore_ws)

        self._set_running(True)
        thread = threading.Thread(
            target=self._run_compare_worker,
            args=worker_args,
            daemon=True,
        )
        thread.start()

    def _run_compare_worker(
        self, mode: str, source_a: str, source_b: str, ignore_ws: bool
    ) -> None:
        try:
            if mode == "github":
                result = compare_local_with_github(
                    source_a,
                    source_b,
                    ignore_whitespace=ignore_ws,
                )
            else:
                result = compare_local_files(
                    source_a,
                    source_b,
                    ignore_whitespace=ignore_ws,
                )
        except CompareError as exc:
            self._dispatch_to_ui(self._handle_error, str(exc))
            return
        except Exception as exc:
            self._dispatch_to_ui(self._handle_error, f"Beklenmeyen hata: {exc}")
            return

        self._dispatch_to_ui(self._handle_result, result)

    def _dispatch_to_ui(self, callback, *args) -> None:
        try:
            self.root.after(0, callback, *args)
        except tk.TclError:
            # Pencere kapatılmış olabilir
            pass

    def _handle_error(self, message: str) -> None:
        self._set_running(False)
        self._last_result = None
        self.copy_btn.configure(state=tk.DISABLED)
        self.html_btn.configure(state=tk.DISABLED)
        self._set_status(f"Hata: {message}", "error")
        self._clear_text_widgets()

    def _handle_result(self, result: DiffResult) -> None:
        self._set_running(False)
        self._last_result = result
        self.html_btn.configure(state=tk.NORMAL)

        if result.is_identical:
            self.copy_btn.configure(state=tk.DISABLED)
            extra = (
                " (boşluklar yok sayılarak)"
                if self.ignore_ws_var.get()
                else ""
            )
            self._set_status(
                f"Sonuç: İki dosya içerik olarak BİREBİR AYNI{extra}. "
                f"({len(result.lines_b)} satır)",
                "identical",
            )
        else:
            self.copy_btn.configure(state=tk.NORMAL)
            self._set_status(
                f"Sonuç: Dosyalar FARKLI — +{result.added_count} ekleme, "
                f"-{result.removed_count} silme ({result.hunk_count} değişiklik bloğu).",
                "diff",
            )

        self._render_unified(result)
        self._render_side_by_side(result)

    def _render_unified(self, result: DiffResult) -> None:
        self.unified_text.configure(state=tk.NORMAL)
        self.unified_text.delete("1.0", tk.END)

        if result.is_identical:
            self.unified_text.insert(
                tk.END,
                "İki dosya içerik olarak birebir aynı. Fark bulunmadı.\n",
                "info",
            )
        else:
            for line in result.unified_diff:
                if line.startswith("+++") or line.startswith("---"):
                    tag = "header"
                elif line.startswith("@@"):
                    tag = "hunk"
                elif line.startswith("+"):
                    tag = "added"
                elif line.startswith("-"):
                    tag = "removed"
                else:
                    tag = "context"
                self.unified_text.insert(tk.END, f"{line}\n", tag)

        self.unified_text.configure(state=tk.DISABLED)

    def _render_side_by_side(self, result: DiffResult) -> None:
        self.left_header.configure(text=result.source_a_label)
        self.right_header.configure(text=result.source_b_label)

        self.left_text.configure(state=tk.NORMAL)
        self.right_text.configure(state=tk.NORMAL)
        self.left_text.delete("1.0", tk.END)
        self.right_text.delete("1.0", tk.END)

        for row in result.side_by_side:
            left_num = f"{row.left_no:>4} │ " if row.left_no is not None else "     │ "
            right_num = f"{row.right_no:>4} │ " if row.right_no is not None else "     │ "

            if row.tag == "equal":
                left_tag, right_tag = "equal", "equal"
            elif row.tag == "delete":
                left_tag, right_tag = "delete", "empty"
            elif row.tag == "insert":
                left_tag, right_tag = "empty", "insert"
            else:
                left_tag = "replace" if row.left_no is not None else "empty"
                right_tag = "replace" if row.right_no is not None else "empty"

            self.left_text.insert(tk.END, left_num, ("lineno", left_tag))
            self.left_text.insert(tk.END, f"{row.left_text}\n", left_tag)

            self.right_text.insert(tk.END, right_num, ("lineno", right_tag))
            self.right_text.insert(tk.END, f"{row.right_text}\n", right_tag)

        self.left_text.configure(state=tk.DISABLED)
        self.right_text.configure(state=tk.DISABLED)

    def _clear_text_widgets(self) -> None:
        for widget in (self.unified_text, self.left_text, self.right_text):
            widget.configure(state=tk.NORMAL)
            widget.delete("1.0", tk.END)
            widget.configure(state=tk.DISABLED)

    def clear_output(self) -> None:
        self._last_result = None
        self.copy_btn.configure(state=tk.DISABLED)
        self.html_btn.configure(state=tk.DISABLED)
        self.left_header.configure(text="Kaynak A")
        self.right_header.configure(text="Kaynak B")
        self._clear_text_widgets()
        self._set_status("Karşılaştırmak için dosya ve kaynak seçin.", "neutral")

    def copy_diff(self) -> None:
        if not self._last_result or not self._last_result.unified_diff:
            return
        text = "\n".join(self._last_result.unified_diff)
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._set_status("Unified diff panoya kopyalandı.", "neutral")

    def open_html_report(self) -> None:
        if not self._last_result:
            return
        try:
            html_content = generate_html_diff(self._last_result)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                suffix=".html",
                prefix="py_compare_",
                delete=False,
            ) as tmp:
                tmp.write(html_content)
                report_path = Path(tmp.name)
            webbrowser.open(report_path.as_uri())
        except Exception as exc:
            messagebox.showerror(
                "HTML Rapor Hatası",
                f"HTML raporu oluşturulamadı: {exc}",
                parent=self.root,
            )


def launch_gui(
    *,
    initial_local: str = "",
    initial_remote: str = "",
    initial_mode: str = "github",
) -> None:
    root = tk.Tk()
    CompareApp(
        root,
        initial_local=initial_local,
        initial_remote=initial_remote,
        initial_mode=initial_mode,
    )
    root.mainloop()
