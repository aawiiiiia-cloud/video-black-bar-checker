#!/usr/bin/env python3
"""
视频黑边检测工具 (GUI版)
双击运行，选择文件夹后一键检测。
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading
import csv
import os
import sys
import subprocess
from pathlib import Path
from datetime import datetime
from collections import Counter

import cv2
import numpy as np

# 跨平台：CREATE_NO_WINDOW 仅 Windows 有
if sys.platform == 'win32':
    _NO_WINDOW_FLAGS = subprocess.CREATE_NO_WINDOW
else:
    _NO_WINDOW_FLAGS = 0


# ═══════════════════════════════════════════
#  核心检测逻辑
# ═══════════════════════════════════════════

VIDEO_EXTENSIONS = {'.mp4', '.mov', '.avi', '.mkv', '.wmv', '.flv', '.webm'}


def _find_ffmpeg():
    """查找 ffmpeg 可执行文件，优先使用项目自带版本"""
    script_dir = Path(__file__).resolve().parent
    # Windows: ffmpeg.exe / Mac: ffmpeg
    for name in ('ffmpeg.exe', 'ffmpeg'):
        local_ffmpeg = script_dir / 'ffmpeg' / name
        if local_ffmpeg.exists():
            return str(local_ffmpeg)
    try:
        subprocess.run(['ffmpeg', '-version'], capture_output=True, timeout=5,
                       creationflags=_NO_WINDOW_FLAGS)
        return 'ffmpeg'
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None


def _batch_verify_ffmpeg(video_path, frame_indices, width, height, ffmpeg_path, threshold):
    """一次 ffmpeg 调用批量解码多帧用于交叉验证（只在 OpenCV 检测到可疑黑边时调用）"""
    if not ffmpeg_path or not frame_indices:
        return None

    try:
        # 用 OR 条件一次选出所有需要验证的帧
        select_expr = '+'.join(f'eq(n\\,{idx})' for idx in frame_indices)
        cmd = [
            ffmpeg_path, '-hide_banner', '-loglevel', 'error',
            '-i', str(video_path),
            '-vf', f'select={select_expr}',
            '-vsync', '0', '-f', 'rawvideo', '-pix_fmt', 'rgb24',
            'pipe:1'
        ]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                creationflags=_NO_WINDOW_FLAGS)
        raw, _ = proc.communicate(timeout=120)
        if proc.returncode != 0:
            return None

        frame_size = width * height * 3
        expected = frame_size * len(frame_indices)
        if len(raw) < expected:
            return None

        # 逐帧解析并检测
        results = {}
        for i, idx in enumerate(frame_indices):
            offset = i * frame_size
            frame = np.frombuffer(raw[offset:offset + frame_size], dtype=np.uint8).reshape((height, width, 3))
            frame_bgr = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
            results[idx] = detect_black_borders(frame_bgr, threshold)

        return results
    except Exception:
        return None


def detect_black_borders(frame, threshold=10):
    """检测单帧的黑边

    真正的黑边特征：mean接近0 且 std接近0（纯黑无变化）
    暗色内容特征：mean可能低但有变化（std > 10），或mean > threshold
    """
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    fh, fw = gray.shape

    # 预计算各行/列均值和标准差
    row_means = np.array([np.mean(gray[r, :]) for r in range(fh)])
    row_stds = np.array([np.std(gray[r, :]) for r in range(fh)])
    col_means = np.array([np.mean(gray[:, c]) for c in range(fw)])
    col_stds = np.array([np.std(gray[:, c]) for c in range(fw)])

    # 纯黑边阈值：mean < 5 且 std < 5
    black_mean_threshold = 5
    black_std_threshold = 5

    # 边界情况：如果画面中心也是纯黑的，说明整个帧都是黑的，不是黑边问题
    center_mean = row_means[fh // 2]
    center_std = row_stds[fh // 2]
    if center_mean < black_mean_threshold and center_std < black_std_threshold:
        return 0, 0, 0, 0

    def is_pure_black(mean_val, std_val):
        """判断是否为纯黑边"""
        return mean_val < black_mean_threshold and std_val < black_std_threshold

    # ── 顶部 ──
    top = 0
    for r in range(fh // 2):
        if is_pure_black(row_means[r], row_stds[r]):
            top = r + 1
        else:
            break

    # ── 底部 ──
    bottom = 0
    for r in range(fh - 1, fh // 2, -1):
        if is_pure_black(row_means[r], row_stds[r]):
            bottom = fh - r
        else:
            break

    # ── 左侧 ──
    left = 0
    for c in range(fw // 2):
        if is_pure_black(col_means[c], col_stds[c]):
            left = c + 1
        else:
            break

    # ── 右侧 ──
    right = 0
    for c in range(fw - 1, fw // 2, -1):
        if is_pure_black(col_means[c], col_stds[c]):
            right = fw - c
        else:
            break

    return top, bottom, left, right


def analyze_video(video_path, sample_count=5, threshold=10, min_short_side=1080):
    """分析一个视频文件（OpenCV 快速检测 + ffmpeg 批量交叉验证），返回结果 dict 或 None"""
    try:
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return None

        container_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        container_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        duration = total_frames / fps if fps > 0 else 0

        positions = sorted(set(int(total_frames * p / 100) for p in [10, 25, 50, 75, 90]))[:sample_count]

        # 第一遍：OpenCV 快速检测所有采样帧
        ocv_results = {}  # {frame_idx: (top, bottom, left, right)}
        for idx in positions:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ret, frame = cap.read()
            if not ret:
                continue
            borders = detect_black_borders(frame, threshold)
            ocv_results[idx] = borders

        cap.release()

        if not ocv_results:
            return None

        # 找出 OpenCV 检测到可疑黑边的帧
        suspicious = [idx for idx, borders in ocv_results.items()
                      if any(b >= 1 for b in borders)]

        # 第二遍：只有存在可疑黑边时才调用 ffmpeg 批量验证（1次调用）
        total_mismatches = 0
        if suspicious:
            ffmpeg_path = _find_ffmpeg()
            ff_results = _batch_verify_ffmpeg(
                str(video_path), suspicious,
                container_w, container_h, ffmpeg_path, threshold
            )

            if ff_results:
                # 交叉验证：逐边取最小值
                for idx in suspicious:
                    if idx in ff_results:
                        ocv_b = ocv_results[idx]
                        ff_b = ff_results[idx]
                        ocv_results[idx] = tuple(min(a, b) for a, b in zip(ocv_b, ff_b))
                        if ocv_b != ocv_results[idx]:
                            total_mismatches += 1

        # 统计众数
        tops = [b[0] for b in ocv_results.values()]
        bottoms = [b[1] for b in ocv_results.values()]
        lefts = [b[2] for b in ocv_results.values()]
        rights = [b[3] for b in ocv_results.values()]

        bt = Counter(tops).most_common(1)[0][0]
        bb = Counter(bottoms).most_common(1)[0][0]
        bl = Counter(lefts).most_common(1)[0][0]
        br = Counter(rights).most_common(1)[0][0]

        content_w = max(1, container_w - bl - br)
        content_h = max(1, container_h - bt - bb)
        has_borders = any(x >= 1 for x in [bt, bb, bl, br])
        short_side = min(content_w, content_h)
        too_small = short_side < min_short_side

        return {
            'file': Path(video_path).name,
            'path': str(video_path),
            'container_w': container_w,
            'container_h': container_h,
            'content_w': content_w,
            'content_h': content_h,
            'border_top': bt,
            'border_bottom': bb,
            'border_left': bl,
            'border_right': br,
            'has_borders': has_borders,
            'too_small': too_small,
            'total_frames': total_frames,
            'fps': round(fps, 2),
            'duration': round(duration, 1),
            'samples': len(tops),
            'decoder_mismatches': total_mismatches,
        }
    except Exception:
        return None


def find_videos(scan_dir, recursive=False):
    """查找目录下的视频文件"""
    scan_dir = Path(scan_dir)
    if recursive:
        files = [f for f in scan_dir.rglob('*') if f.is_file() and f.suffix.lower() in VIDEO_EXTENSIONS]
    else:
        files = [f for f in scan_dir.iterdir() if f.is_file() and f.suffix.lower() in VIDEO_EXTENSIONS]
    return sorted(files)


def format_duration(seconds):
    if seconds < 3600:
        return f"{int(seconds // 60)}:{int(seconds % 60):02d}"
    return f"{int(seconds // 3600)}:{int((seconds % 3600) // 60):02d}:{int(seconds % 60):02d}"


# ═══════════════════════════════════════════
#  GUI 界面
# ═══════════════════════════════════════════

class BlackBarCheckerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("视频黑边检测工具")
        self.root.geometry("960x680")
        self.root.minsize(800, 560)

        self.running = False
        self.stop_flag = False
        self.results = []

        self._build_ui()

    # ── 构建界面 ──

    def _build_ui(self):
        # 顶部: 文件夹选择
        top = ttk.LabelFrame(self.root, text="选择视频文件夹", padding=10)
        top.pack(fill='x', padx=10, pady=(10, 5))

        self.folder_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.folder_var, font=('', 10)).pack(side='left', fill='x', expand=True, padx=(0, 8))
        ttk.Button(top, text="浏览...", command=self._browse_folder).pack(side='left', padx=(0, 4))

        self.recursive_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="包含子文件夹", variable=self.recursive_var).pack(side='left')

        # 设置行
        settings = ttk.LabelFrame(self.root, text="检测设置", padding=10)
        settings.pack(fill='x', padx=10, pady=5)

        ttk.Label(settings, text="采样帧数:").grid(row=0, column=0, sticky='e', padx=(0, 4))
        self.samples_var = tk.IntVar(value=5)
        ttk.Spinbox(settings, from_=1, to=20, textvariable=self.samples_var, width=5).grid(row=0, column=1, padx=(0, 20))

        ttk.Label(settings, text="黑边阈值:").grid(row=0, column=2, sticky='e', padx=(0, 4))
        self.threshold_var = tk.IntVar(value=10)
        ttk.Spinbox(settings, from_=1, to=50, textvariable=self.threshold_var, width=5).grid(row=0, column=3, padx=(0, 20))
        ttk.Label(settings, text="(亮度 0~255，越小越严格)", foreground='gray').grid(row=0, column=4, sticky='w')

        ttk.Label(settings, text="最小短边:").grid(row=1, column=0, sticky='e', padx=(0, 4))
        self.min_short_side_var = tk.IntVar(value=1080)
        ttk.Spinbox(settings, from_=1, to=4320, textvariable=self.min_short_side_var, width=5).grid(row=1, column=1, padx=(0, 20))
        ttk.Label(settings, text="(短边 < 此值判定不合格)", foreground='gray').grid(row=1, column=2, sticky='w')

        # 按钮行
        btn_frame = ttk.Frame(self.root, padding=(10, 5))
        btn_frame.pack(fill='x', padx=10)

        self.start_btn = ttk.Button(btn_frame, text="开始检测", command=self._start)
        self.start_btn.pack(side='left', padx=(0, 8))

        self.stop_btn = ttk.Button(btn_frame, text="停止", command=self._stop, state='disabled')
        self.stop_btn.pack(side='left', padx=(0, 8))

        self.export_btn = ttk.Button(btn_frame, text="导出 CSV 报告", command=self._export_csv, state='disabled')
        self.export_btn.pack(side='left', padx=(0, 8))

        self.clear_btn = ttk.Button(btn_frame, text="清空结果", command=self._clear)
        self.clear_btn.pack(side='left')

        # 进度条 + 状态文字
        prog_frame = ttk.Frame(self.root, padding=(10, 2))
        prog_frame.pack(fill='x', padx=10)

        self.progress_var = tk.DoubleVar(value=0)
        self.progress_bar = ttk.Progressbar(prog_frame, variable=self.progress_var, maximum=100)
        self.progress_bar.pack(side='left', fill='x', expand=True, padx=(0, 10))

        self.status_var = tk.StringVar(value="就绪")
        ttk.Label(prog_frame, textvariable=self.status_var, width=30, anchor='e').pack(side='right')

        # 结果表格
        table_frame = ttk.LabelFrame(self.root, text="检测结果", padding=5)
        table_frame.pack(fill='both', expand=True, padx=10, pady=5)

        columns = ('file', 'status', 'container', 'content', 'ratio', 'borders', 'duration', 'fps')
        self.tree = ttk.Treeview(table_frame, columns=columns, show='headings', height=12)

        self.tree.heading('file', text='文件名')
        self.tree.heading('status', text='结果')
        self.tree.heading('container', text='容器尺寸')
        self.tree.heading('content', text='内容尺寸')
        self.tree.heading('ratio', text='宽高比')
        self.tree.heading('borders', text='黑边 (上/下/左/右)')
        self.tree.heading('duration', text='时长')
        self.tree.heading('fps', text='FPS')

        self.tree.column('file', width=220, minwidth=120)
        self.tree.column('status', width=80, minwidth=60, anchor='center')
        self.tree.column('container', width=100, anchor='center')
        self.tree.column('content', width=100, anchor='center')
        self.tree.column('ratio', width=80, anchor='center')
        self.tree.column('borders', width=140, anchor='center')
        self.tree.column('duration', width=70, anchor='center')
        self.tree.column('fps', width=60, anchor='center')

        scrollbar_y = ttk.Scrollbar(table_frame, orient='vertical', command=self.tree.yview)
        scrollbar_x = ttk.Scrollbar(table_frame, orient='horizontal', command=self.tree.xview)
        self.tree.configure(yscrollcommand=scrollbar_y.set, xscrollcommand=scrollbar_x.set)

        self.tree.grid(row=0, column=0, sticky='nsew')
        scrollbar_y.grid(row=0, column=1, sticky='ns')
        scrollbar_x.grid(row=1, column=0, sticky='ew')
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        # 行颜色 tag
        self.tree.tag_configure('has_border', background='#FFDEDE')
        self.tree.tag_configure('no_border', background='#DEFFDE')
        self.tree.tag_configure('error', background='#FFF3DE')

        # 底部统计栏
        stat_frame = ttk.Frame(self.root, padding=(10, 5))
        stat_frame.pack(fill='x', padx=10)

        self.stat_var = tk.StringVar(value="")
        ttk.Label(stat_frame, textvariable=self.stat_var, font=('', 10)).pack(side='left')

    # ── 事件处理 ──

    def _browse_folder(self):
        folder = filedialog.askdirectory(title="选择视频文件夹")
        if folder:
            self.folder_var.set(folder)

    def _start(self):
        folder = self.folder_var.get().strip()
        if not folder or not os.path.isdir(folder):
            messagebox.showwarning("提示", "请先选择一个有效的视频文件夹")
            return

        self.running = True
        self.stop_flag = False
        self.results.clear()
        self.tree.delete(*self.tree.get_children())
        self.start_btn.config(state='disabled')
        self.stop_btn.config(state='normal')
        self.export_btn.config(state='disabled')
        self.progress_var.set(0)

        thread = threading.Thread(target=self._run_detection, daemon=True)
        thread.start()

    def _stop(self):
        self.stop_flag = True
        self.status_var.set("正在停止...")

    def _clear(self):
        self.results.clear()
        self.tree.delete(*self.tree.get_children())
        self.stat_var.set("")
        self.progress_var.set(0)
        self.status_var.set("就绪")
        self.export_btn.config(state='disabled')

    def _export_csv(self):
        if not self.results:
            return
        folder = self.folder_var.get().strip()
        default_name = f"黑边检测报告_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        default_path = os.path.join(folder, default_name) if folder else default_name

        path = filedialog.asksaveasfilename(
            title="保存 CSV 报告",
            initialdir=folder or '.',
            initialfile=default_name,
            defaultextension='.csv',
            filetypes=[('CSV 文件', '*.csv'), ('所有文件', '*.*')]
        )
        if not path:
            return

        try:
            with open(path, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f)
                writer.writerow([
                    '文件名', '有黑边', '短边不足', '容器宽', '容器高', '内容宽', '内容高',
                    '上黑边', '下黑边', '左黑边', '右黑边', '时长(秒)', 'FPS'
                ])
                for r in self.results:
                    if r is None:
                        continue
                    writer.writerow([
                        r['file'],
                        '是' if r['has_borders'] else '否',
                        '是' if r['too_small'] else '否',
                        r['container_w'], r['container_h'],
                        r['content_w'], r['content_h'],
                        r['border_top'], r['border_bottom'],
                        r['border_left'], r['border_right'],
                        r['duration'], r['fps']
                    ])
            messagebox.showinfo("完成", f"报告已保存:\n{path}")
        except Exception as e:
            messagebox.showerror("错误", f"保存失败:\n{e}")

    # ── 后台检测线程 ──

    def _run_detection(self):
        folder = self.folder_var.get().strip()
        recursive = self.recursive_var.get()
        samples = self.samples_var.get()
        threshold = self.threshold_var.get()
        min_short_side = self.min_short_side_var.get()

        videos = find_videos(folder, recursive)
        total = len(videos)

        if total == 0:
            self.root.after(0, lambda: messagebox.showinfo("提示", "该目录下没有找到视频文件"))
            self.root.after(0, self._finish)
            return

        self.root.after(0, lambda: self.status_var.set(f"找到 {total} 个视频"))

        has_border_count = 0
        no_border_count = 0
        too_small_count = 0
        error_count = 0

        for i, vf in enumerate(videos):
            if self.stop_flag:
                break

            self.root.after(0, lambda name=vf.name, idx=i: self.status_var.set(f"[{idx+1}/{total}] {name}"))
            self.root.after(0, lambda v=i / total * 100: self.progress_var.set(v))

            result = analyze_video(vf, sample_count=samples, threshold=threshold, min_short_side=min_short_side)
            self.results.append(result)

            if result is None:
                error_count += 1
                self.root.after(0, self._add_row, {
                    'file': vf.name, 'status': '无法读取', 'tag': 'error',
                    'container': '-', 'content': '-', 'ratio': '-',
                    'borders': '-', 'duration': '-', 'fps': '-'
                })
            else:
                statuses = []
                tag = 'no_border'

                if result['has_borders']:
                    has_border_count += 1
                    statuses.append("有黑边")
                    tag = 'has_border'

                if result['too_small']:
                    too_small_count += 1
                    statuses.append("短边不足")
                    if tag == 'no_border':
                        tag = 'has_border'  # 复用红色标记

                if statuses:
                    status = "+".join(statuses)
                    borders = f"{result['border_top']}/{result['border_bottom']}/{result['border_left']}/{result['border_right']}"
                    if result.get('decoder_mismatches', 0) > 0:
                        borders += f" (修正{result['decoder_mismatches']}帧)"
                else:
                    no_border_count += 1
                    status = "正常"
                    borders = "-"

                cw, ch = result['container_w'], result['container_h']
                ratio = f"{cw/ch:.2f}:1" if ch else "-"

                self.root.after(0, self._add_row, {
                    'file': result['file'],
                    'status': status,
                    'tag': tag,
                    'container': f"{cw}x{ch}",
                    'content': f"{result['content_w']}x{result['content_h']}",
                    'ratio': ratio,
                    'borders': borders,
                    'duration': format_duration(result['duration']),
                    'fps': str(result['fps']),
                })

        # 更新统计
        checked = has_border_count + no_border_count + too_small_count
        stat_text = f"检测完成: 共 {checked} 个视频"
        if has_border_count:
            stat_text += f"  |  有黑边: {has_border_count}"
        if too_small_count:
            stat_text += f"  |  短边不足: {too_small_count}"
        stat_text += f"  |  正常: {no_border_count}"
        if error_count:
            stat_text += f"  |  无法读取: {error_count}"
        mismatch_total = sum(r.get('decoder_mismatches', 0) for r in self.results if r is not None)
        if mismatch_total:
            stat_text += f"  |  解码器修正: {mismatch_total}帧"

        self.root.after(0, lambda: self.stat_var.set(stat_text))
        self.root.after(0, self._finish)

    def _add_row(self, data):
        self.tree.insert('', 'end', values=(
            data['file'], data['status'], data['container'],
            data['content'], data['ratio'], data['borders'],
            data['duration'], data['fps']
        ), tags=(data['tag'],))
        # 自动滚动到最后一条
        children = self.tree.get_children()
        if children:
            self.tree.see(children[-1])

    def _finish(self):
        self.running = False
        self.progress_var.set(100)
        self.status_var.set("检测完成")
        self.start_btn.config(state='normal')
        self.stop_btn.config(state='disabled')
        if self.results:
            self.export_btn.config(state='normal')


def main():
    root = tk.Tk()

    # Windows DPI 适配
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    # 设置 ttk 主题
    style = ttk.Style()
    available = style.theme_names()
    for preferred in ['vista', 'clam', 'default']:
        if preferred in available:
            style.theme_use(preferred)
            break

    app = BlackBarCheckerApp(root)
    root.mainloop()


if __name__ == '__main__':
    main()
