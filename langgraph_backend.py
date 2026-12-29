from dotenv import load_dotenv
import os
from langgraph.graph import StateGraph, START, END
from typing import TypedDict, Annotated
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph.message import add_messages
from langgraph.checkpoint.sqlite import SqliteSaver
import sqlite3

load_dotenv()

# State definition
class ChatState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    chat_name: str

# LLM definition
llm = ChatGoogleGenerativeAI(model="gemini-3.1-flash-lite")

# Separate model for chat titles, with tight limits so a slow call can't hold things up
title_llm = ChatGoogleGenerativeAI(
    model="gemini-3.1-flash-lite",
    timeout=10,
    max_retries=0,
    max_output_tokens=20,
)

conn = sqlite3.connect(database="chatbot.db", check_same_thread=False)

# node fucntions
def chat_node(state: ChatState):

    response = llm.invoke(state['messages'])
    return {'messages': [response]}

def check_name(state: ChatState):
    if state.get('chat_name'):
        return {}

    first_msg = state['messages'][0].text
    prompt = (
        "Write a title of at most 5 words for a chat that starts with this message. "
        "Reply with only the title, no quotes.\n\n"
        f"Message: {first_msg}"
    )
    try:
        return {'chat_name': title_llm.invoke(prompt).text.strip()}
    except Exception:
        # Fall back to the start of the message if the title call fails or times out
        return {'chat_name': first_msg[:40]}


def fetch_all_threads():
    all_threads = {}
    for checkpoint in checkpointer.list(None):
        thread_id = checkpoint.config['configurable']['thread_id']
        if thread_id not in all_threads:
            title = checkpoint.checkpoint['channel_values'].get('chat_name')
            all_threads[thread_id] = {'chat_name': title or 'New Chat'}

    return all_threads

checkpointer = SqliteSaver(conn=conn) 
# Graph definition
graph = StateGraph(ChatState)
graph.add_node('chat_node', chat_node)
graph.add_node('set_chat_name', check_name)
# The answer and the title run at the same time
graph.add_edge(START, 'chat_node')
graph.add_edge(START, 'set_chat_name')
graph.add_edge('chat_node', END)
graph.add_edge('set_chat_name', END)
chatbot = graph.compile(checkpointer=checkpointer)

# # Main workflow
# while True:
#     user_question = input("Ask me something:")
#     print('User:', user_question)

#     if user_question.strip() in ['exit', 'bye', 'end', 'quit']:
#         print("Conversation ended. Re-run program to ask something")
#         break

#     config = {'configurable': {'thread_id': '1'}}
#     response = chatbot.invoke({'messages': [HumanMessage(content = user_question)]}, config = config)

#     print('AI:', response['messages'][-1].content)
#     print(config['configurable']['thread_id'])


     