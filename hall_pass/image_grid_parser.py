import tkinter as tk
from tkinter import filedialog, scrolledtext, ttk
from PIL import Image, ImageTk, ImageDraw, ImageFont
import os
import io
import json
import re
import threading
from vision_processor import VisionProcessor

# UI Constants
THEMES = {
    "dark": {
        "bg": "#202124",
        "fg": "#e8eaed",
        "canvas_bg": "#171717",
        "panel_bg": "#2d2e31",
        "accent": "#8ab4f8",
        "btn_bg": "#3c4043",
        "btn_solve": "#1A73E8",
        "btn_chat": "#34a853",
        "box_fill": "",
        "chat_user": "#1A73E8",
        "chat_ai": "#3c4043"
    },
    "light": {
        "bg": "#f8f9fa",
        "fg": "#202124",
        "canvas_bg": "#ffffff",
        "panel_bg": "#ffffff",
        "accent": "#1A73E8",
        "btn_bg": "#e8eaed",
        "btn_solve": "#1A73E8",
        "btn_chat": "#34a853",
        "box_fill": "",
        "chat_user": "#e8f0fe",
        "chat_ai": "#f1f3f4"
    }
}

class DraggableTextBox:
    def __init__(self, parent_app, x, y, w=150, h=60, text="AI Target"):
        self.app = parent_app
        self.canvas = parent_app.canvas
        self.x, self.y = x, y
        self.w, self.h = w, h
        self.font_size = 12
        self.text_content = text
        self.text_color = "black"
        self.is_selected = False
        self.is_editing = False
        self.is_resizing = False
        self.tag = f"box_{id(self)}"
        
        # Initial draw will create the items
        self.draw()
        
    def draw(self):
        zoom = self.app.zoom_level
        sx = self.x * zoom + self.app.img_ox
        sy = self.y * zoom + self.app.img_oy
        sw = self.w * zoom
        sh = self.h * zoom
        h_size = 8 * zoom
        radius = 10 * zoom
        
        theme = self.app.current_theme
        outline_color = theme["accent"] if self.is_selected else "blue"
        fill_color = theme["box_fill"]
        
        # Check if the items still exist on the canvas
        if not self.canvas.find_withtag(self.tag):
            # Create persistent items
            # Using create_polygon with smooth=True for "curves"
            self.rect = self.app.create_rounded_rect(sx, sy, sx + sw, sy + sh, radius, fill=fill_color, outline=outline_color, width=2, tags=(self.tag, "box"))
            self.txt = self.canvas.create_text(sx + 10, sy + 10, text=self.text_content, anchor=tk.NW, fill=self.text_color, font=("Arial", max(8, int(self.font_size * zoom)), "bold"), tags=(self.tag, "text"), width=sw-20)
            self.handle = self.canvas.create_rectangle(sx + sw - h_size, sy + sh - h_size, sx + sw + h_size, sy + sh + h_size, fill="white", outline=outline_color, tags=(self.tag, "handle"))
            
            # Bind events specifically to these items/tags
            self.canvas.tag_bind(self.tag, "<ButtonPress-1>", self.on_click)
            self.canvas.tag_bind(self.tag, "<B1-Motion>", self.on_drag)
            self.canvas.tag_bind(self.tag, "<Double-Button-1>", self.start_edit)
            self.canvas.tag_bind(self.handle, "<B1-Motion>", self.on_resize)
        else:
            # Update coordinates for all parts of the box
            # For the polygon, we have to recalculate the points
            points = self.app.get_rounded_rect_points(sx, sy, sx + sw, sy + sh, radius)
            self.canvas.coords(self.rect, *points)
            self.canvas.coords(self.txt, sx + 10, sy + 10)
            self.canvas.coords(self.handle, sx + sw - h_size, sy + sh - h_size, sx + sw + h_size, sy + sh + h_size)
        
        # Update visual styles
        self.canvas.itemconfig(self.rect, outline=outline_color, fill=fill_color)
        self.canvas.itemconfig(self.txt, text=self.text_content, fill=self.text_color, font=("Arial", max(8, int(self.font_size * zoom)), "bold"), width=sw-20)

    def on_click(self, event):
        self.app.select_box(self)
        self.start_mouse_x, self.start_mouse_y = event.x, event.y
        self.orig_x, self.orig_y = self.x, self.y
        self.orig_w, self.orig_h = self.w, self.h
        
        # Explicitly check if the handle was clicked to prevent movement during resize
        item = self.canvas.find_closest(event.x, event.y)[0]
        self.is_resizing = (item == self.handle)

    def on_drag(self, event):
        if self.is_resizing: return # Prioritize resizing
        zoom = self.app.zoom_level
        self.x = self.orig_x + (event.x - self.start_mouse_x) / zoom
        self.y = self.orig_y + (event.y - self.start_mouse_y) / zoom
        self.draw()

    def on_resize(self, event):
        zoom = self.app.zoom_level
        self.w = max(40, self.orig_w + (event.x - self.start_mouse_x) / zoom)
        self.h = max(20, self.orig_h + (event.y - self.start_mouse_y) / zoom)
        self.draw()
        return "break"

    def start_edit(self, event=None):
        if self.is_editing: return
        self.is_editing = True
        self.edit_entry = tk.Entry(self.canvas, font=("Arial", self.font_size, "bold"), bd=0)
        self.edit_entry.insert(0, self.text_content)
        self.edit_entry.focus_set()
        zoom = self.app.zoom_level
        sx = self.x * zoom + self.app.img_ox
        sy = self.y * zoom + self.app.img_oy
        self.edit_window = self.canvas.create_window(sx, sy, window=self.edit_entry, anchor=tk.NW, width=self.w * zoom, height=self.h * zoom)
        self.edit_entry.bind("<Return>", self.stop_edit)
        self.edit_entry.bind("<FocusOut>", self.stop_edit)

    def stop_edit(self, event=None):
        if not self.is_editing: return
        self.text_content = self.edit_entry.get()
        self.is_editing = False
        self.canvas.delete(self.edit_window)
        self.edit_entry.destroy()
        self.draw()

class ImageGridParser:
    def __init__(self, root):
        self.root = root
        self.root.title("Hall Pass AI")
        self.original_letter_image = None
        self.text_boxes = []
        self.zoom_level = 0.5
        self.show_grid = True
        self.deep_think_active = False
        self.active_box = None
        self.img_ox, self.img_oy = 0, 0
        self.show_chat = False
        self.chat_history = []
        self.current_json_data = []
        self.theme_mode = "dark"
        self.current_theme = THEMES[self.theme_mode]
        self.vision_processor = VisionProcessor()
        
        # Pen Tool State
        self.drawing_active = False
        self.all_strokes = []
        self.current_stroke = []
        
        self.root.configure(bg=self.current_theme["bg"])
        self.setup_ui()
        self.apply_theme()

    def get_rounded_rect_points(self, x1, y1, x2, y2, r):
        # Defines points for a rounded rectangle to be used with smooth=True
        return [x1+r, y1, x2-r, y1, x2, y1, x2, y1+r, x2, y2-r, x2, y2, x2-r, y2, x1+r, y2, x1, y2, x1, y2-r, x1, y1+r, x1, y1]

    def create_rounded_rect(self, x1, y1, x2, y2, r, **kwargs):
        points = self.get_rounded_rect_points(x1, y1, x2, y2, r)
        return self.canvas.create_polygon(points, **kwargs, smooth=True)

    def setup_ui(self):
        # Top Bar
        self.top_frame = tk.Frame(self.root, bg=self.current_theme["bg"])
        self.top_frame.pack(side=tk.TOP, fill=tk.X)
        
        self.control_frame = tk.Frame(self.top_frame, bg=self.current_theme["bg"])
        self.control_frame.pack(side=tk.TOP, fill=tk.X, padx=10, pady=10)
        
        btn_style = {"relief": tk.FLAT, "padx": 15, "pady": 5, "font": ("Arial", 10, "bold")}
        
        tk.Button(self.control_frame, text="📁 Load Image", command=self.load_image, bg=self.current_theme["btn_bg"], fg=self.current_theme["fg"], **btn_style).pack(side=tk.LEFT, padx=5)
        
        self.solve_btn = tk.Button(self.control_frame, text="✨ Solve", command=self.solve_with_image_model, bg=self.current_theme["btn_solve"], fg="white", **btn_style)
        self.solve_btn.pack(side=tk.LEFT, padx=5)

        self.export_btn = tk.Button(self.control_frame, text="📄 Export PDF", command=self.export_to_pdf, bg=self.current_theme["btn_chat"], fg="white", **btn_style)
        self.export_btn.pack(side=tk.LEFT, padx=5)

        self.ai_menu_btn = tk.Menubutton(self.control_frame, text="🤖 AI Tools", bg=self.current_theme["btn_bg"], fg=self.current_theme["fg"], **btn_style)
        self.ai_menu_obj = tk.Menu(self.ai_menu_btn, tearoff=0, bg=self.current_theme["panel_bg"], fg=self.current_theme["fg"])
        self.ai_menu_btn["menu"] = self.ai_menu_obj
        self.ai_menu_obj.add_command(label="Solve", command=self.solve_with_image_model)
        self.ai_menu_obj.add_checkbutton(label="Deep Think", command=self.toggle_deep_think)
        self.ai_menu_obj.add_checkbutton(label="Switch to Fallback Model", command=self.toggle_model)
        self.ai_menu_obj.add_command(label="Refine Layout", command=self.refine_layout)
        self.ai_menu_btn.pack(side=tk.LEFT, padx=5)

        self.chat_toggle_btn = tk.Button(self.control_frame, text="💬 Chat", command=self.toggle_chat, bg=self.current_theme["btn_chat"], fg="white", **btn_style)
        self.chat_toggle_btn.pack(side=tk.LEFT, padx=5)
        
        tk.Button(self.control_frame, text="🌓", command=self.toggle_theme, bg=self.current_theme["btn_bg"], fg=self.current_theme["fg"], relief=tk.FLAT, font=("Arial", 12)).pack(side=tk.RIGHT, padx=10)

        # Formatting Bar
        self.formatting_frame = tk.Frame(self.top_frame, bg=self.current_theme["panel_bg"], pady=5)
        self.formatting_frame.pack(side=tk.TOP, fill=tk.X)
        
        tk.Label(self.formatting_frame, text=" Text Styling:", bg=self.current_theme["panel_bg"], fg=self.current_theme["fg"], font=("Arial", 9, "bold")).pack(side=tk.LEFT, padx=5)
        
        self.font_size_var = tk.StringVar(value="12")
        self.size_menu = tk.OptionMenu(self.formatting_frame, self.font_size_var, "8", "12", "18", "24", command=self.update_font_size)
        self.size_menu.config(bg=self.current_theme["btn_bg"], fg=self.current_theme["fg"], relief=tk.FLAT, font=("Arial", 9))
        self.size_menu.pack(side=tk.LEFT, padx=5)
        
        tk.Button(self.formatting_frame, text="Black", command=lambda: self.set_text_color("black"), bg="black", fg="white", relief=tk.FLAT, font=("Arial", 8)).pack(side=tk.LEFT, padx=2)
        tk.Button(self.formatting_frame, text="Red", command=lambda: self.set_text_color("red"), bg="red", fg="white", relief=tk.FLAT, font=("Arial", 8)).pack(side=tk.LEFT, padx=2)
        tk.Button(self.formatting_frame, text="Blue", command=lambda: self.set_text_color("blue"), bg="blue", fg="white", relief=tk.FLAT, font=("Arial", 8)).pack(side=tk.LEFT, padx=2)
        
        self.status_label = tk.Label(self.control_frame, text="● Ready", fg="#34a853", bg=self.current_theme["bg"], font=("Arial", 9, "bold"))
        self.status_label.pack(side=tk.RIGHT, padx=20)
        
        # Main container
        self.main_container = tk.Frame(self.root, bg=self.current_theme["bg"])
        self.main_container.pack(expand=True, fill=tk.BOTH)

        self.canvas = tk.Canvas(self.main_container, bg=self.current_theme["canvas_bg"], highlightthickness=0)
        self.canvas.pack(side=tk.LEFT, expand=True, fill=tk.BOTH, padx=2, pady=2)
        self.canvas.bind("<Button-1>", lambda e: self.canvas.focus_set())
        self.canvas.bind("<MouseWheel>", self.on_zoom)
        
        # Chat Panel
        self.chat_frame = tk.Frame(self.main_container, width=400, bg=self.current_theme["panel_bg"])
        chat_header = tk.Frame(self.chat_frame, bg=self.current_theme["bg"], pady=10)
        chat_header.pack(fill=tk.X)
        tk.Label(chat_header, text="AI ASSISTANT", bg=self.current_theme["bg"], fg=self.current_theme["fg"], font=("Arial", 10, "bold")).pack()

        self.chat_display = scrolledtext.ScrolledText(self.chat_frame, state='disabled', wrap=tk.WORD, font=("Arial", 10), bg=self.current_theme["canvas_bg"], fg=self.current_theme["fg"], bd=0, highlightthickness=1, highlightbackground=self.current_theme["btn_bg"])
        self.chat_display.pack(expand=True, fill=tk.BOTH, padx=10, pady=5)
        
        self.chat_input_container = tk.Frame(self.chat_frame, bg=self.current_theme["panel_bg"])
        self.chat_input_container.pack(fill=tk.X, padx=10, pady=10)
        
        self.chat_entry = tk.Entry(self.chat_input_container, font=("Arial", 11), bg=self.current_theme["bg"], fg=self.current_theme["fg"], insertbackground=self.current_theme["fg"], bd=0, highlightthickness=1, highlightbackground=self.current_theme["btn_bg"])
        self.chat_entry.pack(side=tk.LEFT, expand=True, fill=tk.X, ipady=8, padx=(0, 5))
        self.chat_entry.bind("<Return>", lambda e: self.send_chat_message())
        
        tk.Button(self.chat_input_container, text="Send", command=self.send_chat_message, bg=self.current_theme["btn_solve"], fg="white", relief=tk.FLAT, font=("Arial", 10, "bold"), padx=15).pack(side=tk.LEFT)
        
        self.bottom_spacer = tk.Frame(self.chat_frame, height=50, bg=self.current_theme["panel_bg"])
        self.bottom_spacer.pack(fill=tk.X)
        
        tk.Button(self.chat_frame, text="Reset Conversation", command=self.reset_chat, bg=self.current_theme["bg"], fg="#ea4335", relief=tk.FLAT, font=("Arial", 9)).pack(fill=tk.X, padx=10, pady=5)

        self.root.bind("<Configure>", lambda e: self.draw_everything())

    def apply_theme(self):
        theme = self.current_theme
        self.root.configure(bg=theme["bg"])
        self.top_frame.configure(bg=theme["bg"])
        self.control_frame.configure(bg=theme["bg"])
        self.formatting_frame.configure(bg=theme["panel_bg"])
        self.main_container.configure(bg=theme["bg"])
        self.canvas.configure(bg=theme["canvas_bg"])
        self.chat_frame.configure(bg=theme["panel_bg"])
        self.chat_display.configure(bg=theme["canvas_bg"], fg=theme["fg"], highlightbackground=theme["btn_bg"])
        self.chat_entry.configure(bg=theme["bg"], fg=theme["fg"], insertbackground=theme["fg"], highlightbackground=theme["btn_bg"])
        self.chat_input_container.configure(bg=theme["panel_bg"])
        self.bottom_spacer.configure(bg=theme["panel_bg"])
        self.status_label.configure(bg=theme["bg"])
        
        for widget in self.control_frame.winfo_children():
            if isinstance(widget, tk.Button) or isinstance(widget, tk.Menubutton):
                if widget == self.solve_btn:
                    widget.configure(bg=theme["btn_solve"])
                elif widget == self.chat_toggle_btn or widget == getattr(self, 'export_btn', None):
                    widget.configure(bg=theme["btn_chat"])
                elif widget == getattr(self, 'pen_btn', None):
                    bg = theme["accent"] if self.drawing_active else theme["btn_bg"]
                    fg = "white" if self.drawing_active else theme["fg"]
                    widget.configure(bg=bg, fg=fg)
                else:
                    widget.configure(bg=theme["btn_bg"], fg=theme["fg"])
        
        for widget in self.formatting_frame.winfo_children():
            if isinstance(widget, tk.Label):
                widget.configure(bg=theme["panel_bg"], fg=theme["fg"])
        
        self.ai_menu_obj.configure(bg=theme["panel_bg"], fg=theme["fg"])
        self.draw_everything()

    def toggle_theme(self):
        self.theme_mode = "light" if self.theme_mode == "dark" else "dark"
        self.current_theme = THEMES[self.theme_mode]
        self.apply_theme()

    def toggle_chat(self):
        self.show_chat = not self.show_chat
        if self.show_chat:
            self.chat_frame.pack(side=tk.RIGHT, fill=tk.Y)
        else:
            self.chat_frame.pack_forget()
        self.draw_everything()

    def send_chat_message(self):
        query = self.chat_entry.get().strip()
        if not query: return
        self.chat_entry.delete(0, tk.END)
        self.update_chat_display("You", query)
        self.chat_history.append({'role': 'user', 'content': query})
        threading.Thread(target=self._chat_thread, args=(query,), daemon=True).start()

    def _chat_thread(self, query):
        response = self.vision_processor.get_chat_response(query, self.chat_history[:-1], self.current_json_data)
        self.root.after(0, self._on_chat_response, response)

    def _on_chat_response(self, response):
        self.chat_history.append({'role': 'assistant', 'content': response})
        self.update_chat_display("AI", response)

    def update_chat_display(self, sender, text):
        self.chat_display.config(state='normal')
        tag = sender.lower()
        self.chat_display.insert(tk.END, f"{sender}: ", ("bold", tag))
        self.chat_display.insert(tk.END, f"{text}\n\n")
        theme = self.current_theme
        color = theme["accent"] if sender == "You" else "#34a853"
        self.chat_display.tag_configure(tag, foreground=color)
        self.chat_display.tag_configure("bold", font=("Arial", 10, "bold"))
        self.chat_display.see(tk.END)
        self.chat_display.config(state='disabled')

    def reset_chat(self):
        self.chat_history = []
        self.chat_display.config(state='normal')
        self.chat_display.delete('1.0', tk.END)
        self.chat_display.config(state='disabled')
        self.update_chat_display("System", "Chat context cleared. Ready for your questions.")

    def load_image(self):
        p = filedialog.askopenfilename()
        if not p: return
        img = Image.open(p).convert("RGB")
        self.original_letter_image = img.resize((900, 1200), Image.Resampling.LANCZOS)
        self.text_boxes = []
        self.current_json_data = []
        self.reset_chat()
        self.draw_everything()

    def update_font_size(self, size):
        if self.active_box: self.active_box.font_size = int(size); self.active_box.draw()

    def set_text_color(self, color):
        if self.active_box: self.active_box.text_color = color; self.active_box.draw()

    def select_box(self, box):
        if self.active_box: self.active_box.is_selected = False; self.active_box.draw()
        self.active_box = box
        self.active_box.is_selected = True
        self.active_box.draw()

    def on_zoom(self, event):
        self.zoom_level *= 1.1 if event.delta > 0 else 0.9
        self.zoom_level = max(0.1, min(self.zoom_level, 5.0))
        self.draw_everything()

    def draw_everything(self):
        self.canvas.update_idletasks()
        self.canvas.delete("all")
        if not self.original_letter_image: return
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        sw = int(self.original_letter_image.width * self.zoom_level)
        sh = int(self.original_letter_image.height * self.zoom_level)
        self.img_ox, self.img_oy = (cw - sw) // 2, (ch - sh) // 2
        
        self.photo = ImageTk.PhotoImage(self.original_letter_image.resize((sw, sh), Image.Resampling.BILINEAR))
        self.canvas.create_image(self.img_ox, self.img_oy, anchor=tk.NW, image=self.photo)
        
        theme = self.current_theme
        if self.show_grid:
            grid_color = "#5f6368" if self.theme_mode == "dark" else "gray"
            for x in range(0, 901, 100):
                sx = x * self.zoom_level + self.img_ox
                self.canvas.create_line(sx, self.img_oy, sx, self.img_oy + sh, fill=grid_color, dash=(2, 2))
                self.canvas.create_text(sx, self.img_oy - 10, text=str(x), fill=theme["fg"])
            for y in range(0, 1201, 100):
                sy = y * self.zoom_level + self.img_oy
                self.canvas.create_line(self.img_ox, sy, self.img_ox + sw, sy, fill=grid_color, dash=(2, 2))
                self.canvas.create_text(self.img_ox - 20, sy, text=str(y), fill=theme["fg"])
        for box in self.text_boxes: box.draw()

    def solve_with_image_model(self):
        if not self.original_letter_image: return
        ai_image = self.original_letter_image.copy()
        draw = ImageDraw.Draw(ai_image)
        for x in range(0, 901, 100):
            draw.line([(x, 0), (x, 1200)], fill="red", width=2)
            draw.text((x + 5, 5), str(x), fill="red")
        for y in range(0, 1201, 100):
            draw.line([(0, y), (900, y)], fill="red", width=2)
            draw.text((5, y + 5), str(y), fill="red")
            
        self.solve_btn.config(state=tk.DISABLED, text="⌛ Solving...")
        img_byte_arr = io.BytesIO()
        ai_image.save(img_byte_arr, format='JPEG', quality=95)
        threading.Thread(target=self._solve_thread, args=(img_byte_arr.getvalue(),), daemon=True).start()

    def _solve_thread(self, image_bytes):
        prompt = 'Identify and SOLVE every question. Output JSON: {"question": "...", "question_coordinates": [x, y], "answer": "...", "answer_coordinates": [x, y]}. Image is 900x1200. The "answer" field MUST NOT be empty.'
        solution = self.vision_processor.solve_worksheet(image_bytes=image_bytes, custom_prompt=prompt)
        self.root.after(0, self._on_solve_complete, solution)

    def _on_solve_complete(self, solution):
        self.solve_btn.config(state=tk.NORMAL, text="✨ Solve")
        self.vision_processor.save_refined_text(solution)
        self.root.after(100, lambda: self.add_ai_annotations(solution))

    def add_ai_annotations(self, solution_text):
        self.canvas.update()
        try:
            clean_text = solution_text.strip()
            if clean_text.startswith("```"):
                clean_text = re.sub(r'^```(?:json)?\s*', '', clean_text)
                clean_text = re.sub(r'\s*```$', '', clean_text)
            match = re.search(r'\[.*\]', clean_text, re.DOTALL)
            if not match: return
            json_blob = match.group(0)
            data = json.loads(json_blob)
            if not isinstance(data, list): return
            
            self.current_json_data = data
            for item in data:
                coords = item.get('answer_coordinates') or item.get('coordinates')
                text_val = item.get('answer') or item.get('text') or ""
                if coords and isinstance(coords, list) and len(coords) >= 2:
                    try:
                        x, y = float(coords[0]), float(coords[1])
                        if 0.0 <= x <= 1.05 and 0.0 <= y <= 1.05:
                            x *= 900; y *= 1200
                        sanitized_x = max(0, min(900, x))
                        sanitized_y = max(0, min(1200, y))
                        
                        # Smart sizing: Estimate width based on text length, cap at 450 (half page)
                        est_w = min(450, 40 + len(str(text_val)) * 8)
                        # Estimate height based on wrap
                        lines = (len(str(text_val)) * 8 // 450) + 1
                        est_h = max(40, lines * 25)
                        
                        self.text_boxes.append(DraggableTextBox(self, sanitized_x, sanitized_y, w=est_w, h=est_h, text=str(text_val)))
                    except: pass
            self.draw_everything()
        except: pass

    def refine_layout(self): pass
    def toggle_model(self):
        self.vision_processor.force_offline = not self.vision_processor.force_offline
        self.status_label.config(text="● Offline" if self.vision_processor.force_offline else "● Ready", fg="#ea4335" if self.vision_processor.force_offline else "#34a853")

    def toggle_deep_think(self): self.deep_think_active = not self.deep_think_active
    def toggle_grid(self): self.show_grid = not self.show_grid; self.draw_everything()

    def export_to_pdf(self):
        if not self.original_letter_image:
            return
        
        file_path = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF files", "*.pdf")])
        if not file_path:
            return

        # Create a clean copy of the original image
        export_image = self.original_letter_image.copy()
        draw = ImageDraw.Draw(export_image)
        
        # Use a basic font
        try:
            # Try to load a system font, fallback to default
            font_path = "arial.ttf" # Common on Windows
            if not os.path.exists(font_path):
                font_path = "C:\\Windows\\Fonts\\arial.ttf"
        except:
            font_path = None

        for box in self.text_boxes:
            try:
                if font_path:
                    font = ImageFont.truetype(font_path, box.font_size)
                else:
                    font = ImageFont.load_default()
            except:
                font = ImageFont.load_default()

            self._draw_wrapped_text(draw, box.text_content, box.x, box.y, box.w, font, box.text_color)

        # Draw Pen Strokes
        for stroke in self.all_strokes:
            if len(stroke) > 1:
                draw.line(stroke, fill="black", width=2)

        # Save as PDF
        export_image.save(file_path, "PDF", resolution=100.0)
        self.update_chat_display("System", f"Exported successfully to {file_path}")

    def _draw_wrapped_text(self, draw, text, x, y, max_width, font, fill):
        words = text.split(' ')
        lines = []
        current_line = []

        for word in words:
            test_line = ' '.join(current_line + [word])
            # getbbox returns (left, top, right, bottom)
            w = draw.textbbox((0, 0), test_line, font=font)[2]
            if w <= max_width:
                current_line.append(word)
            else:
                lines.append(' '.join(current_line))
                current_line = [word]
        lines.append(' '.join(current_line))

        line_height = draw.textbbox((0, 0), "Ay", font=font)[3] + 4
        for i, line in enumerate(lines):
            draw.text((x, y + i * line_height), line, font=font, fill=fill)

    def add_text_box(self): self.text_boxes.append(DraggableTextBox(self, 20, 20)); self.draw_everything()

    def toggle_pen(self):
        self.drawing_active = not self.drawing_active
        self.canvas.config(cursor="pencil" if self.drawing_active else "")
        self.apply_theme() # Refresh button styling

    def on_canvas_click(self, event):
        self.canvas.focus_set()
        if self.drawing_active:
            ix, iy = self.screen_to_image(event.x, event.y)
            self.current_stroke = [(ix, iy)]

    def on_canvas_drag(self, event):
        if self.drawing_active and self.current_stroke:
            ix, iy = self.screen_to_image(event.x, event.y)
            self.current_stroke.append((ix, iy))
            # Live preview
            zoom = self.zoom_level
            prev_x, prev_y = self.current_stroke[-2]
            self.canvas.create_line(
                prev_x * zoom + self.img_ox, prev_y * zoom + self.img_oy,
                ix * zoom + self.img_ox, iy * zoom + self.img_oy,
                fill="black", width=2, tags="preview_stroke"
            )

    def on_canvas_release(self, event):
        if self.drawing_active and self.current_stroke:
            if len(self.current_stroke) > 1:
                self.all_strokes.append(list(self.current_stroke))
            self.current_stroke = []
            self.draw_everything() # Redraw all to clear preview and show persistent lines

    def screen_to_image(self, sx, sy):
        ix = (sx - self.img_ox) / self.zoom_level
        iy = (sy - self.img_oy) / self.zoom_level
        return ix, iy

    def on_close(self): self.root.destroy(); os._exit(0)

if __name__ == "__main__":
    root = tk.Tk()
    root.geometry("1200x900")
    app = ImageGridParser(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()
