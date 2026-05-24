from core.brain import Brain
from core.memory import Memory

memory = Memory("data/test_memory.json")
brain = Brain()

# 1. Save a fact
fact = "Aditya's favorite color is blue."
memory.save_fact(fact)

# 2. Ask a question about it
query = "Hey ATLAS, do you know what my favorite color is?"
context = memory.get_formatted_memory()
print(f"Memory Context: {context}")

response = brain.generate_response(query, memory_context=context)
print(f"Response: {response}")
