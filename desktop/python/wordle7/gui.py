from __future__ import annotations

import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .solver import (
    DEFAULT_WORD_LENGTH,
    GRAY,
    GREEN,
    SUPPORTED_WORD_LENGTHS,
    YELLOW,
    GuessRecord,
    clean_word,
    feedback_to_text,
    parse_feedback,
    score_guess,
)
from .solver import WordleSolver
from .wordlists import load_default_word_lists

COLORS = {
    GRAY: ("#3f4752", "#d7dde7", "灰"),
    YELLOW: ("#c7a43a", "#121417", "黄"),
    GREEN: ("#4f9d69", "#f4fff8", "绿"),
}
EMPTY = -1
EMPTY_COLOR = ("#101418", "#778292", "")


class WordleApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.word_length = DEFAULT_WORD_LENGTH
        self.solver = self._make_solver(self.word_length)
        self.feedback: list[int] = [EMPTY] * self.word_length
        self.feedback_cursor = 0
        self.compute_generation = 0

        self.title_var = tk.StringVar(value=self._title_text())
        self.guess_var = tk.StringVar()
        self.answer_var = tk.StringVar()
        self.raw_feedback_var = tk.StringVar()
        self.status_var = tk.StringVar()
        self.mode_var = tk.StringVar()
        self.candidate_var = tk.StringVar()
        self.length_var = tk.StringVar(value=f"{self.word_length} 字母")

        self.title(self._title_text())
        self.geometry("1120x740")
        self.minsize(1000, 660)
        self.configure(bg="#101418")

        self._build_style()
        self._build_layout()
        self._bind_shortcuts()
        self._refresh()

    def _make_solver(self, word_length: int) -> WordleSolver:
        common, extended = load_default_word_lists(word_length)
        return WordleSolver(common, extended, word_length=word_length)

    def _title_text(self) -> str:
        return f"{self.word_length} 字母 Wordle 解题器"

    def _build_style(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Treeview", background="#151b22", foreground="#e8edf3", fieldbackground="#151b22", rowheight=30)
        style.configure("Treeview.Heading", background="#202833", foreground="#f3f6fb", font=("Segoe UI", 10, "bold"))
        style.map("Treeview", background=[("selected", "#2b6cb0")])

    def _build_layout(self) -> None:
        header = tk.Frame(self, bg="#101418")
        header.pack(fill="x", padx=24, pady=(20, 12))

        tk.Label(
            header,
            textvariable=self.title_var,
            bg="#101418",
            fg="#f5f7fb",
            font=("Segoe UI", 26, "bold"),
        ).pack(side="left")

        tk.Label(
            header,
            textvariable=self.status_var,
            bg="#101418",
            fg="#9da8b7",
            font=("Segoe UI", 11),
        ).pack(side="right", pady=(10, 0))

        body = tk.Frame(self, bg="#101418")
        body.pack(fill="both", expand=True, padx=24, pady=12)
        body.columnconfigure(0, weight=0, minsize=400)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        left = tk.Frame(body, bg="#151b22", highlightthickness=1, highlightbackground="#26313d")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 16))

        right = tk.Frame(body, bg="#101418")
        right.grid(row=0, column=1, sticky="nsew")

        self._build_input_panel(left)
        self._build_results_panel(right)

    def _build_input_panel(self, parent: tk.Frame) -> None:
        tk.Label(parent, text="词长", bg="#151b22", fg="#f5f7fb", font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=20, pady=(20, 8))
        length_row = tk.Frame(parent, bg="#151b22")
        length_row.pack(fill="x", padx=20, pady=(0, 18))
        self.length_combo = ttk.Combobox(
            length_row,
            textvariable=self.length_var,
            values=[f"{length} 字母" for length in SUPPORTED_WORD_LENGTHS],
            state="readonly",
            width=12,
            font=("Segoe UI", 11, "bold"),
        )
        self.length_combo.pack(side="left", fill="x", expand=True)
        self.length_combo.bind("<<ComboboxSelected>>", lambda _event: self._change_word_length())

        tk.Label(parent, text="当前猜测", bg="#151b22", fg="#f5f7fb", font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=20, pady=(0, 8))

        self.guess_entry = tk.Entry(
            parent,
            textvariable=self.guess_var,
            bg="#0f1318",
            fg="#f5f7fb",
            insertbackground="#f5f7fb",
            relief="flat",
            font=("Consolas", 22, "bold"),
            justify="center",
        )
        self.guess_entry.pack(fill="x", padx=20, ipady=8)
        self.guess_entry.bind("<KeyRelease>", lambda _event: self._limit_guess())

        answer_frame = tk.Frame(parent, bg="#151b22")
        answer_frame.pack(fill="x", padx=20, pady=(14, 4))
        tk.Label(answer_frame, text="谜底（可选）", bg="#151b22", fg="#9da8b7", font=("Segoe UI", 10)).pack(side="left")
        self.answer_entry = tk.Entry(
            answer_frame,
            textvariable=self.answer_var,
            bg="#0f1318",
            fg="#e8edf3",
            insertbackground="#f5f7fb",
            relief="flat",
            width=12,
            font=("Consolas", 12, "bold"),
            justify="center",
        )
        self.answer_entry.pack(side="right", ipady=4)
        self.answer_entry.bind("<KeyRelease>", lambda _event: self._limit_answer())

        self.tiles_frame = tk.Frame(parent, bg="#151b22")
        self.tiles_frame.pack(padx=20, pady=18)
        self.tile_buttons: list[tk.Button] = []
        self._rebuild_tiles()

        raw_frame = tk.Frame(parent, bg="#151b22")
        raw_frame.pack(fill="x", padx=20, pady=(4, 12))
        tk.Label(raw_frame, text="反馈文本", bg="#151b22", fg="#9da8b7", font=("Segoe UI", 10)).pack(side="left")
        self.raw_entry = tk.Entry(
            raw_frame,
            textvariable=self.raw_feedback_var,
            bg="#0f1318",
            fg="#e8edf3",
            insertbackground="#f5f7fb",
            relief="flat",
            width=12,
            font=("Consolas", 12, "bold"),
            justify="center",
        )
        self.raw_entry.pack(side="right", ipady=4)
        self.raw_entry.bind("<Return>", lambda _event: self._apply_raw_feedback())

        button_frame = tk.Frame(parent, bg="#151b22")
        button_frame.pack(fill="x", padx=20, pady=8)
        self._button(button_frame, "提交反馈", self._add_feedback, "#2b6cb0").pack(fill="x", pady=4)
        self._button(button_frame, "根据谜底填充反馈", self._fill_feedback_from_answer, "#2f855a").pack(fill="x", pady=4)
        self._button(button_frame, "填入首选推荐", self._use_top_guess, "#285e61").pack(fill="x", pady=4)
        self._button(button_frame, "撤销上一轮", self._undo, "#4a5568").pack(fill="x", pady=4)
        self._button(button_frame, "重置", self._reset, "#742a2a").pack(fill="x", pady=4)
        self._button(button_frame, "导入当前词长词库", self._import_words, "#5a4a89").pack(fill="x", pady=4)

        info = tk.Frame(parent, bg="#101418", highlightthickness=1, highlightbackground="#26313d")
        info.pack(fill="x", padx=20, pady=(18, 12))
        tk.Label(info, textvariable=self.mode_var, bg="#101418", fg="#f5f7fb", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=14, pady=(12, 2))
        tk.Label(info, textvariable=self.candidate_var, bg="#101418", fg="#9da8b7", font=("Segoe UI", 10), justify="left").pack(anchor="w", padx=14, pady=(0, 12))

        legend = tk.Frame(parent, bg="#151b22")
        legend.pack(fill="x", padx=20, pady=(12, 20))
        self._legend_item(legend, GRAY, "1 灰：不在谜底中").pack(anchor="w", pady=2)
        self._legend_item(legend, YELLOW, "2 黄：字母存在，位置不对").pack(anchor="w", pady=2)
        self._legend_item(legend, GREEN, "3 绿：字母和位置都正确").pack(anchor="w", pady=2)

    def _build_results_panel(self, parent: tk.Frame) -> None:
        parent.rowconfigure(2, weight=1)
        parent.columnconfigure(0, weight=1)

        history_shell = tk.Frame(parent, bg="#151b22", highlightthickness=1, highlightbackground="#26313d")
        history_shell.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        history_header = tk.Frame(history_shell, bg="#151b22")
        history_header.pack(fill="x", padx=16, pady=(14, 8))
        tk.Label(history_header, text="猜测记录", bg="#151b22", fg="#f5f7fb", font=("Segoe UI", 15, "bold")).pack(side="left")
        tk.Label(history_header, text="每一行对应一轮猜测和反馈", bg="#151b22", fg="#9da8b7", font=("Segoe UI", 10)).pack(side="right", pady=(4, 0))
        self.history_board = tk.Frame(history_shell, bg="#151b22")
        self.history_board.pack(fill="x", padx=16, pady=(0, 14))

        top = tk.Frame(parent, bg="#101418")
        top.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        tk.Label(top, text="推荐下一猜", bg="#101418", fg="#f5f7fb", font=("Segoe UI", 17, "bold")).pack(side="left")

        columns = ("word", "entropy", "expected", "worst", "answer", "source")
        self.tree = ttk.Treeview(parent, columns=columns, show="headings")
        headings = {
            "word": "单词",
            "entropy": "信息量",
            "expected": "预计剩余",
            "worst": "最坏剩余",
            "answer": "答案候选",
            "source": "模式",
        }
        widths = {"word": 120, "entropy": 100, "expected": 130, "worst": 90, "answer": 90, "source": 100}
        for column in columns:
            self.tree.heading(column, text=headings[column])
            self.tree.column(column, width=widths[column], anchor="center")
        self.tree.grid(row=2, column=0, sticky="nsew")
        self.tree.bind("<Double-1>", lambda _event: self._use_selected_guess())

        bottom = tk.Frame(parent, bg="#101418")
        bottom.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        tk.Label(
            bottom,
            text="快捷键：1=灰，2=黄，3=绿，0=回退清空上一格，Enter 空猜测时填首选，有猜测时提交。谜底只填充反馈，不参与推荐。",
            bg="#101418",
            fg="#778292",
            font=("Segoe UI", 10),
        ).pack(side="left")

    def _rebuild_tiles(self) -> None:
        for child in self.tiles_frame.winfo_children():
            child.destroy()
        self.tile_buttons.clear()
        for index in range(self.word_length):
            button = tk.Button(
                self.tiles_frame,
                text="",
                width=3 if self.word_length >= 8 else 4,
                height=2,
                relief="flat",
                font=("Segoe UI", 15, "bold"),
                command=lambda i=index: self._cycle_tile(i),
            )
            button.grid(row=0, column=index, padx=4)
            self.tile_buttons.append(button)
        self._paint_tiles()

    def _legend_item(self, parent: tk.Widget, state: int, text: str) -> tk.Frame:
        row = tk.Frame(parent, bg="#151b22")
        bg, fg, _label = COLORS[state]
        tk.Label(row, text="", width=2, height=1, bg=bg, fg=fg).pack(side="left", padx=(0, 8))
        tk.Label(row, text=text, bg="#151b22", fg="#9da8b7", font=("Segoe UI", 10)).pack(side="left")
        return row

    def _bind_shortcuts(self) -> None:
        self.bind_all("<Key-1>", lambda _event: self._shortcut_feedback(GRAY))
        self.bind_all("<Key-2>", lambda _event: self._shortcut_feedback(YELLOW))
        self.bind_all("<Key-3>", lambda _event: self._shortcut_feedback(GREEN))
        self.bind_all("<Key-0>", lambda _event: self._shortcut_backspace())
        self.bind("<Return>", lambda _event: self._submit_shortcut())

    def _button(self, parent: tk.Widget, text: str, command, bg: str) -> tk.Button:
        button = tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg="#f8fafc",
            activebackground=bg,
            activeforeground="#ffffff",
            relief="flat",
            font=("Segoe UI", 11, "bold"),
            cursor="hand2",
            pady=8,
        )
        button.bind("<Return>", lambda _event: "break")
        return button

    def _change_word_length(self) -> None:
        new_length = int(self.length_var.get().split()[0])
        if new_length == self.word_length:
            return
        self.word_length = new_length
        self.solver = self._make_solver(new_length)
        self.title(self._title_text())
        self.title_var.set(self._title_text())
        self.guess_entry.configure(width=new_length)
        self.answer_entry.configure(width=max(8, new_length + 2))
        self.raw_entry.configure(width=max(8, new_length + 2))
        self.guess_var.set("")
        self.answer_var.set("")
        self.raw_feedback_var.set("")
        self.feedback = [EMPTY] * self.word_length
        self.feedback_cursor = 0
        self._rebuild_tiles()
        self._refresh()

    def _limit_guess(self) -> None:
        cleaned = "".join(char for char in self.guess_var.get().lower() if char.isalpha())[: self.word_length]
        if cleaned != self.guess_var.get():
            self.guess_var.set(cleaned)

    def _limit_answer(self) -> None:
        cleaned = "".join(char for char in self.answer_var.get().lower() if char.isalpha())[: self.word_length]
        if cleaned != self.answer_var.get():
            self.answer_var.set(cleaned)

    def _cycle_tile(self, index: int) -> None:
        if self.feedback[index] == EMPTY:
            self.feedback[index] = GRAY
        else:
            self.feedback[index] = (self.feedback[index] + 1) % 3
        self.feedback_cursor = min(index + 1, self.word_length)
        self._paint_tiles()

    def _paint_tiles(self) -> None:
        for index, button in enumerate(self.tile_buttons):
            bg, fg, label = COLORS.get(self.feedback[index], EMPTY_COLOR)
            border = 3 if index == self.feedback_cursor and self.feedback_cursor < self.word_length else 1
            button.configure(
                bg=bg,
                fg=fg,
                activebackground=bg,
                activeforeground=fg,
                text=label,
                highlightthickness=border,
                highlightbackground="#f5f7fb" if border == 3 else "#151b22",
            )
        if all(item in (GRAY, YELLOW, GREEN) for item in self.feedback):
            self.raw_feedback_var.set(feedback_to_text(tuple(self.feedback)))
        else:
            self.raw_feedback_var.set("")

    def _apply_raw_feedback(self) -> str:
        try:
            self.feedback = list(parse_feedback(self.raw_feedback_var.get(), self.word_length))
            self.feedback_cursor = self.word_length
            self._paint_tiles()
        except ValueError as exc:
            messagebox.showerror("反馈无效", str(exc))
        return "break"

    def _shortcut_feedback(self, state: int) -> str:
        if self.feedback_cursor >= self.word_length:
            return "break"
        self.feedback[self.feedback_cursor] = state
        self.feedback_cursor += 1
        self._paint_tiles()
        return "break"

    def _shortcut_backspace(self) -> str:
        self.feedback_cursor = max(0, self.feedback_cursor - 1)
        self.feedback[self.feedback_cursor] = EMPTY
        self._paint_tiles()
        return "break"

    def _submit_shortcut(self) -> str:
        if not clean_word(self.guess_var.get(), self.word_length):
            self._fill_guess_from_top_recommendation()
            return "break"
        self._add_feedback()
        return "break"

    def _add_feedback(self) -> None:
        guess = clean_word(self.guess_var.get(), self.word_length)
        if not guess:
            messagebox.showerror("猜测无效", f"请输入恰好 {self.word_length} 个英文字母。")
            return
        if not all(item in (GRAY, YELLOW, GREEN) for item in self.feedback):
            if not self._try_fill_feedback_from_answer(guess):
                messagebox.showerror("反馈未完成", f"请先输入 {self.word_length} 个反馈格：1=灰，2=黄，3=绿；按 0 可回退。")
                return
        try:
            self.solver.add_guess(guess, tuple(self.feedback))
        except ValueError as exc:
            messagebox.showerror("反馈无效", str(exc))
            return
        self._reset_round_inputs(clear_answer=False)
        self._refresh()

    def _fill_feedback_from_answer(self) -> None:
        guess = clean_word(self.guess_var.get(), self.word_length)
        if not guess:
            messagebox.showerror("猜测无效", f"请输入恰好 {self.word_length} 个英文字母。")
            return
        if not self._try_fill_feedback_from_answer(guess):
            messagebox.showerror("谜底无效", f"谜底需要恰好 {self.word_length} 个英文字母；不想自动填充反馈时可以留空。")

    def _try_fill_feedback_from_answer(self, guess: str) -> bool:
        answer = clean_word(self.answer_var.get(), self.word_length)
        if not answer:
            return False
        self.feedback = list(score_guess(guess, answer))
        self.feedback_cursor = self.word_length
        self._paint_tiles()
        return True

    def _undo(self) -> None:
        self.solver.undo()
        self._refresh()

    def _reset(self) -> None:
        self.solver.reset()
        self._reset_round_inputs(clear_answer=False)
        self._refresh()

    def _reset_round_inputs(self, *, clear_answer: bool) -> None:
        self.guess_var.set("")
        if clear_answer:
            self.answer_var.set("")
        self.feedback = [EMPTY] * self.word_length
        self.feedback_cursor = 0
        self.raw_feedback_var.set("")
        self._paint_tiles()

    def _import_words(self) -> None:
        path = filedialog.askopenfilename(title="导入词库", filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as handle:
                added = self.solver.import_words(handle.readlines(), as_common=False)
        except OSError as exc:
            messagebox.showerror("导入失败", str(exc))
            return
        messagebox.showinfo("导入完成", f"已新增 {added} 个 {self.word_length} 字母单词。")
        self._refresh()

    def _use_top_guess(self) -> None:
        self._fill_guess_from_top_recommendation()

    def _fill_guess_from_top_recommendation(self) -> bool:
        first = self.tree.get_children()
        if first:
            word = self.tree.item(first[0], "values")[0]
            self.guess_var.set(word)
            return True
        return False

    def _use_selected_guess(self) -> None:
        selected = self.tree.selection()
        if selected:
            word = self.tree.item(selected[0], "values")[0]
            self.guess_var.set(word)

    def _refresh(self) -> None:
        self._paint_tiles()
        self._render_history()
        self.status_var.set("正在计算...")
        self.tree.delete(*self.tree.get_children())
        self.compute_generation += 1
        generation = self.compute_generation
        solver = self.solver
        threading.Thread(target=self._compute_recommendations, args=(generation, solver), daemon=True).start()

    def _compute_recommendations(self, generation: int, solver: WordleSolver) -> None:
        candidates, mode = solver.candidates()
        scores = solver.recommendations(limit=30)
        self.after(0, lambda: self._render_results(generation, solver, candidates, mode, scores))

    def _render_results(self, generation, solver, candidates, mode, scores) -> None:
        if generation != self.compute_generation or solver is not self.solver:
            return
        self.tree.delete(*self.tree.get_children())
        for score in scores:
            if score.source == "optimized":
                score_source = f"优化试探:{score.base_word}" if score.base_word else "优化试探"
            else:
                score_source = {"extended": "大词表", "synthetic": "兜底"}.get(score.source, score.source)
            self.tree.insert(
                "",
                "end",
                values=(
                    score.word,
                    f"{score.entropy:.3f}",
                    f"{score.expected_remaining:.2f}",
                    score.worst_bucket,
                    "是" if score.is_possible_answer else "试探",
                    score_source,
                ),
            )
        mode_text = {"extended": "大词表真实词", "synthetic": "非真词兜底"}.get(mode, mode)
        self.mode_var.set(f"当前模式：{mode_text}")
        self.candidate_var.set(f"词长：{self.word_length} 字母；候选数量：{len(candidates)}")
        if mode == "synthetic":
            self.candidate_var.set(f"词长：{self.word_length} 字母；候选数量：{len(candidates)}\n真实词已耗尽，正在使用非真词兜底。")
        self.status_var.set(f"已输入 {len(self.solver.history)} 轮，剩余 {len(candidates)} 个候选")

    def _render_history(self) -> None:
        for child in self.history_board.winfo_children():
            child.destroy()

        if not self.solver.history:
            empty = tk.Frame(self.history_board, bg="#101418", height=54)
            empty.pack(fill="x")
            empty.pack_propagate(False)
            tk.Label(
                empty,
                text=f"还没有提交过猜测。先填入一个 {self.word_length} 字母单词，再输入反馈。",
                bg="#101418",
                fg="#778292",
                font=("Segoe UI", 10),
            ).pack(anchor="w", padx=12, pady=16)
            return

        for round_index, record in enumerate(self.solver.history, start=1):
            assert isinstance(record, GuessRecord)
            row = tk.Frame(self.history_board, bg="#151b22")
            row.pack(fill="x", pady=3)

            tk.Label(row, text=f"{round_index}", width=3, bg="#151b22", fg="#9da8b7", font=("Segoe UI", 10, "bold")).pack(side="left", padx=(0, 8))

            for letter, state in zip(record.guess.upper(), record.feedback):
                bg, fg, _label = COLORS[state]
                tk.Label(row, text=letter, width=3, height=1, bg=bg, fg=fg, font=("Consolas", 15, "bold"), relief="flat").pack(side="left", padx=3, ipady=4)

            tk.Label(
                row,
                text=feedback_to_text(record.feedback),
                width=max(7, self.word_length + 2),
                bg="#151b22",
                fg="#9da8b7",
                font=("Consolas", 11, "bold"),
            ).pack(side="left", padx=(14, 0))


def main() -> None:
    app = WordleApp()
    app.mainloop()
