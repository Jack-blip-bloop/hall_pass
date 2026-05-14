import ollama
import os
import io
import re
import json
import socket
from PIL import Image

# Initialize the client explicitly for local connection
client = ollama.Client(host='http://localhost:11434')

class VisionProcessor:
    def __init__(self, primary_model="gemma3:12b-cloud", fallback_model="qwen3.5:0.8b"):
        self.primary_model = primary_model
        self.fallback_model = fallback_model
        self.client = client
        self.force_offline = False

    def check_connection(self, host="8.8.8.8", port=53, timeout=2):
        """Check internet connectivity."""
        try:
            socket.setdefaulttimeout(timeout)
            socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect((host, port))
            return True
        except Exception:
            return False

    def get_model(self):
        """Returns the primary model if connected, otherwise fallback."""
        if self.force_offline:
            print("DEBUG: Model switch triggered: User Manual Override (Force Offline).")
            return self.fallback_model
        
        if not self.check_connection():
            print("DEBUG: Model switch triggered: Connection Error (No internet).")
            return self.fallback_model
            
        return self.primary_model

    def calculate(self, expression):
        try:
            # Remove whitespace
            clean_expr = re.sub(r'\s+', '', expression)

            # Check if it's just a simple number (integer or float)
            if re.match(r'^-?\d+(\.\d+)?$', clean_expr):
                return clean_expr  # Return as is, no calculation needed

            # Check for valid math characters
            if not re.match(r'^[0-9+\-*/().]+$', clean_expr):
                return "Error: Unsupported characters"

            # Evaluate the expression in a restricted environment
            result = eval(clean_expr, {"__builtins__": None}, {})
            return str(result)
        except Exception as e:
            return f"Error: {str(e)}"

    def ocr_extract(self, image_path=None, image_bytes=None):
        try:
            model = self.get_model()
            print(f"DEBUG: Using model {model} for OCR")

            if image_bytes is None and image_path:
                with Image.open(image_path) as img:
                    rgb_img = img.convert("RGB")
                    img_byte_arr = io.BytesIO()
                    rgb_img.save(img_byte_arr, format='JPEG', quality=80)
                    image_bytes = img_byte_arr.getvalue()

            # Attempt primary call, fallback if exception
            try:
                response = self.client.generate(model=model, prompt='Transcribe every number and word in this image accurately. List them line by line.', images=[image_bytes])
            except Exception as e:
                print(f"DEBUG: Primary OCR model failed, falling back: {e}")
                response = self.client.generate(model=self.fallback_model, prompt='Transcribe every number and word in this image accurately. List them line by line.', images=[image_bytes])

            extracted_text = response['response']
            proj_dir = os.path.dirname(os.path.abspath(__file__))
            text_dir = os.path.join(proj_dir, "text")
            if not os.path.exists(text_dir):
                os.makedirs(text_dir)
            file_path = os.path.join(text_dir, "raw_output.txt")
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(extracted_text)
            return extracted_text
        except Exception as e:
            print(f"DEBUG: OCR Extraction failed: {e}")
            return ""

    def solve_text_only(self, json_data):
        """
        Takes existing JSON data and asks the AI to fill in empty 'answer' fields.
        Does not send the image to save tokens.
        """
        model = self.get_model()
        prompt = f"Here is a JSON structure of worksheet questions and their coordinates. Some answers are empty. Please fill them in accurately, keeping the exact same structure and coordinates. Return ONLY the final JSON array. Data: {json.dumps(json_data)}"

        print(f"DEBUG: Triggering text-only pass with model: {model}...")
        try:
            try:
                response = self.client.chat(model=model, messages=[{'role': 'user', 'content': prompt}])
            except Exception as e:
                print(f"DEBUG: Primary text-only model failed: {e}")
                print(f"DEBUG: Attempting fallback to: {self.fallback_model}...")
                response = self.client.chat(model=self.fallback_model, messages=[{'role': 'user', 'content': prompt}])

            if response and hasattr(response, 'message') and response.message.content:
                print("DEBUG: Text-only pass received response.")
                return response.message.content
            else:
                print("DEBUG: Text-only pass received empty or invalid response.")
                return None
        except Exception as e:
            print(f"DEBUG: CRITICAL ERROR in text-only solving: {type(e).__name__}: {str(e)}")
            import traceback
            traceback.print_exc()
            return None

    def get_chat_response(self, query, chat_history, context_json):
        """
        Provides an explanation or answer based on worksheet JSON and conversation history.
        """
        model = self.get_model()
        system_prompt = (
            "You are an educational assistant. You have access to a JSON representation of a worksheet "
            "with questions and their answers. Your job is to explain how answers were found when asked "
            "about specific questions (referencing their numbers). For general questions, provide helpful answers. "
            "Context (Current Worksheet JSON):\n" + json.dumps(context_json, indent=2)
        )
        
        messages = [{'role': 'system', 'content': system_prompt}]
        messages.extend(chat_history)
        messages.append({'role': 'user', 'content': query})
        
        try:
            response = self.client.chat(model=model, messages=messages)
            return response.message.content
        except Exception as e:
            return f"Chat Error: {str(e)}"

    def save_refined_text(self, refined_text):
        """
        Saves the AI-generated solution to the text folder.
        """
        proj_dir = os.path.dirname(os.path.abspath(__file__))
        text_dir = os.path.join(proj_dir, "text")
        if not os.path.exists(text_dir):
            os.makedirs(text_dir)
            
        file_path = os.path.join(text_dir, "refined_text.txt")
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(refined_text)
        return file_path

    def solve_worksheet(self, image_path=None, custom_prompt="", image_bytes=None, deep_think=False, is_correction=False):
        # Base system instruction with balanced attention
        system_instruction = "You are a helpful student. Treat all content (text, tables, equations, and diagrams) with equal importance. Your primary goal is comprehensive OCR and logical comprehension."
        system_instruction += "\n1. CALIBRATION: Map the image to the 900x1200 grid using red grid lines."
        system_instruction += "\n2. SCANNING: Scan the image top-to-bottom, left-to-right. For EVERY problem (text or math), identify the question (including its number if present or clearly sequenced, e.g., '1. '), locate the answer space, and map the coordinates."
        system_instruction += "\n3. TOOL USAGE: Use the 'calculate' tool ONLY for complex, multi-step math that requires verification. Do not use it for basic arithmetic or text-based tasks."
        system_instruction += "\n4. OUTPUT: Return ONLY the raw JSON array. (0,0) is top-left."
        system_instruction += f"\n\nContext: {custom_prompt if custom_prompt.strip() else 'Act as a helpful student. Provide clear answers.'}"
        
        # Few-shot example guidance to be added in user content
        few_shot_guidance = "\n\nEXAMPLE OUTPUT: [{\"question\": \"1. Define photosynthesis\", \"question_coordinates\": [100, 200], \"answer\": \"The process by which plants make food\", \"answer_coordinates\": [100, 300]}]"
        
        # Guardrails and reasoning instructions based on deep_think mode
        if deep_think:
            system_instruction += "\n\nThink step-by-step. Identify the problem, locate the answer blank or space, call the tool if needed, and then explain the result. Provide answers as JSON. Provide reasoning before the final JSON."
            user_content = "Identify and SOLVE every question or problem. If a question is a 'fill-in-the-blank', fill in the blank accurately. You MUST always answer the question directly, not just restate it unless specifically requested to. Default to providing a direct answer, but recognize that some questions may be intended as fill-in-the-blank. YOU MUST include the question number in the 'question' field (e.g., '5. Why...') if it exists or follows a clear sequence. DO NOT invent numbers if none exist. YOU MUST USE THE RED GRID LINES AND LABELS to determine coordinates (based on 900x1200). Do not guess locations visually. Find each question's label and use the grid to calculate the center of the question and the blank space for the answer. The 'answer' field MUST contain the actual solution to the problem and MUST NOT be empty."
            temp = 0.5
        else:
            system_instruction += "\n\nDo not provide internal reasoning. Provide ONLY the final JSON array. Schema: {\"question\": \"string\", \"question_coordinates\": [x, y], \"answer\": \"string\", \"answer_coordinates\": [x, y]}."
            user_content = 'Identify and SOLVE every question and problem. If a question is a "fill-in-the-blank", fill in the blank accurately. You MUST always answer the question directly, not just restate it unless specifically requested to. Default to providing a direct answer, but recognize that some questions may be intended as fill-in-the-blank. YOU MUST include the question number in the "question" field (e.g., "5. Why...") if it exists or follows a clear sequence. DO NOT invent numbers if none exist. YOU MUST USE THE RED GRID LINES AND LABELS (based on 900x1200). Do not guess locations visually. Find each question\'s label and use the grid to calculate the center of the question and the blank space for the answer. Output ONLY a raw JSON array. The "answer" field MUST contain the actual solution to the problem and MUST NOT be empty.' + few_shot_guidance
            temp = 0.1
        
        # Override user_content if in correction mode
        if is_correction:
            user_content = custom_prompt  # The 'prompt' passed in refine_layout()
            
        messages = [
            {'role': 'system', 'content': system_instruction},
            {'role': 'user', 'content': user_content, 'images': [image_bytes]},
        ]

        model = self.get_model()
        try:
            try:
                print(f"DEBUG: Using model {model} for solving")
                response = self.client.chat(model=model, messages=messages, tools=[{'type': 'function', 'function': {'name': 'calculate', 'description': 'OPTIONAL: Use this for mathematical expressions that require calculation. Input a string like "5 + 5".', 'parameters': {'type': 'object', 'properties': {'expression': {'type': 'string', 'description': 'The math expression to evaluate.'}}, 'required': ['expression']}}}])
            except Exception as e:
                print(f"DEBUG: Primary model failed, falling back: {e}")
                response = self.client.chat(model=self.fallback_model, messages=messages)

            # Handle tool calls
            while response.message.tool_calls:
                messages.append(response.message)
                for tool in response.message.tool_calls:
                    if tool.function.name == 'calculate':
                        expr = tool.function.arguments.get('expression', '')
                        result = self.calculate(expr)
                        messages.append({'role': 'tool', 'content': result})
                response = self.client.chat(model=model, messages=messages)

            return response.message.content
        except Exception as e:
            return f"Error: {str(e)}"
