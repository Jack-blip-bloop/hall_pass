import os
os.environ["OLLAMA_NUM_GPU"] = "1"
os.environ["OLLAMA_MAX_VRAM_PERCENT"] = "70" # Tells Ollama it can try to use up to 70% of your RAM
import tkinter as tk
from image_grid_parser import ImageGridParser

if __name__ == "__main__":
    root = tk.Tk()
    root.geometry("1600x900")
    app = ImageGridParser(root)
    root.mainloop()
