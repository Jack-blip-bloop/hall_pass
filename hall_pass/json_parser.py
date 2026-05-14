import json

data_json = """
[
  {
    "question": "1. Which country is located the farthest north?",
    "answer": "Canada",
    "coordinates": [
      671,
      223
    ]
  },
  {
    "question": "2. Which colony is located farthest to the south?",
    "answer": "Florida",
    "coordinates": [
      671,
      895
    ]
  },
  {
    "question": "3. Which region is farthest to the north?",
    "answer": "New England",
    "coordinates": [
      671,
      671
    ]
  },
  {
    "question": "4. Which colony is directly north of South Carolina?",
    "answer": "North Carolina",
    "coordinates": [
      671,
      1119
    ]
  }
]
"""

def process_extracted_data(json_str):
    try:
        parsed_data = json.loads(json_str)
        for item in parsed_data:
            print(f"Question: {item['question']}")
            print(f"  Answer: {item['answer']}")
            print(f"  Location: X={item['coordinates'][0]}, Y={item['coordinates'][1]}")
            print("-" * 30)
    except json.JSONDecodeError as e:
        print(f"Error parsing JSON: {e}")

if __name__ == "__main__":
    process_extracted_data(data_json)
