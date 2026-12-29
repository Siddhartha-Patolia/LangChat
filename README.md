# LangChat

A multi-conversation chatbot built with **LangGraph**, **Google Gemini** and **Streamlit**. Replies stream in as they are generated, every conversation is saved to SQLite and can be resumed later, and each chat gets an automatic title. Runs can be traced in **LangSmith**.

## Features

- **Streaming replies:** the answer appears as Gemini generates it.
- **Multiple conversations:** start a new chat at any time, and switch between past chats from the sidebar.
- **Resume where you left off:** each chat has its own thread ID, and its full history is saved, so the bot remembers earlier messages when you come back.
- **Saved across restarts:** conversations are stored in a local SQLite database (`chatbot.db`).
- **Automatic chat titles:** a short title is generated from your first message and replaces "New Chat" in the sidebar. If the title call fails or takes over 10 seconds, the start of your first message is used instead.
- **LangSmith tracing:** every chat turn is traced, and LangSmith's Threads view groups the traces by conversation.

## Architecture

The app has two files:

| File | Role |
|---|---|
| `ui.py` | Streamlit front end: chat window, sidebar, streaming display, session state |
| `langgraph_backend.py` | LangGraph graph, Gemini models, SQLite checkpointer, chat list lookup |

```mermaid
flowchart LR
    User((User)) <--> UI["Streamlit UI<br/>ui.py"]
    UI <-->|"stream / get_state"| Graph["LangGraph chatbot<br/>langgraph_backend.py"]
    Graph <-->|"model calls"| Gemini["Google Gemini<br/>gemini-3.1-flash-lite"]
    Graph <-->|"checkpoints"| DB[("SQLite<br/>chatbot.db")]
    Graph -.->|"traces"| LS["LangSmith"]
```

### The graph

Each message you send runs the graph once. Both nodes start at the same time, so generating the title never delays the answer.

```mermaid
flowchart TD
    START([START]) --> chat_node[chat_node<br/>generates the reply]
    START --> set_chat_name[set_chat_name<br/>generates the title, first message only]
    chat_node --> END([END])
    set_chat_name --> END
```

| Node | What it does |
|---|---|
| `chat_node` | Sends the whole conversation to Gemini and adds the reply to `messages`. |
| `set_chat_name` | If the chat has no title yet, asks Gemini for a title of at most 5 words and saves it to `chat_name`. Otherwise it does nothing. It uses a separate model with a 10-second timeout, no retries and a 20-token output limit. |

The graph state has two fields:

```python
class ChatState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]  # new messages are appended
    chat_name: str                                        # the chat's title
```

### How a message flows through the app

```mermaid
sequenceDiagram
    participant U as User
    participant UI as Streamlit (ui.py)
    participant G as LangGraph
    participant DB as SQLite

    U->>UI: types a message
    UI->>UI: add chat to sidebar as "New Chat" (first message only)
    UI->>G: stream(message, thread_id)
    G->>DB: load this thread's history
    par
        G-->>UI: reply text from chat_node, streamed
    and
        G->>G: set_chat_name creates the title
    end
    G->>DB: save new checkpoint
    UI->>G: get_state(thread_id)
    G-->>UI: chat_name
    UI->>UI: rename sidebar button, rerun page
```

Some details:

- **Conversation memory comes from the checkpointer.** The UI only sends the new message. LangGraph loads the earlier messages for that `thread_id` from SQLite, and `add_messages` appends the new ones.
- **Only the answer is shown.** `stream_mode="messages"` streams text from every LLM call in the graph, including the title. The UI keeps only the chunks where `metadata["langgraph_node"] == "chat_node"`.
- **Past chats are read from the database.** On startup, `fetch_all_threads()` reads the saved thread IDs and titles from the checkpointer, so the sidebar is rebuilt after a restart or page refresh.
- **Reopening a chat** loads its messages with `chatbot.get_state(...)` and converts them for display.

## Project structure

```
ChatBot/
├── ui.py                  # Streamlit app
├── langgraph_backend.py   # LangGraph graph, models and checkpointer
├── requirements.txt
├── .gitignore
└── README.md
```

These files are created locally and are not committed: `.env` (your keys), `chatbot.db` (your conversations), and `env/` (the virtual environment).

## Setup

### Requirements

- Python 3.10 or later. The app was developed with Python 3.14.
- A Google Gemini API key, from [Google AI Studio](https://aistudio.google.com/apikey).
- Optional: a [LangSmith](https://smith.langchain.com) API key, for tracing.

### 1. Clone and install

```bash
git clone git@github.com:Siddhartha-Patolia/LangChat.git
cd LangChat

python3 -m venv env
source env/bin/activate        # Windows: env\Scripts\activate
pip install -r requirements.txt
```

### 2. Add your keys

Create a file named `.env` in the project folder:

```bash
GOOGLE_API_KEY=your-gemini-api-key

# Optional: LangSmith tracing (see below)
LANGCHAIN_TRACING_V2=true
LANGCHAIN_API_KEY=your-langsmith-api-key
LANGCHAIN_PROJECT=LangChat
```

`.env` is listed in `.gitignore`, so it won't be committed.

### 3. Run

Run this from the project folder:

```bash
python -m streamlit run ui.py
```

Then open http://localhost:8501.

- **Run it from the project folder.** `chatbot.db` is created in the folder you run from, so starting the app somewhere else gives you a separate, empty chat history.
- **`python -m streamlit` uses the Streamlit in your virtual environment.** If you run plain `streamlit` and see `ModuleNotFoundError`, another copy of Streamlit is being used.
- **To clear all chats,** stop the app and delete `chatbot.db` and any `chatbot.db-*` files next to it.

## LangSmith integration

LangSmith records each run of the graph, including both nodes, every Gemini call, the prompts, replies, token counts and timings. This is useful for debugging slow or wrong answers.

### Turning it on

There is no tracing code in the app: LangChain and LangGraph send traces automatically when these environment variables are set:

| Variable | Value |
|---|---|
| `LANGCHAIN_TRACING_V2` | `true` to turn tracing on |
| `LANGCHAIN_API_KEY` | your LangSmith API key |
| `LANGCHAIN_PROJECT` | the LangSmith project to send traces to; it's created if it doesn't exist |
| `LANGCHAIN_ENDPOINT` | only needed if your LangSmith workspace is not on the default US server; use your workspace's API URL |

To turn tracing off, remove `LANGCHAIN_TRACING_V2` or set it to `false`.

### What you'll see

Each message you send creates one trace named **`chat_turn`**, set by `run_name` in the config in `ui.py`:

```python
CONFIG = {
    'configurable': {'thread_id': thread_id},   # used by the checkpointer
    'metadata': {'thread_id': thread_id},       # used by LangSmith to group traces
    'run_name': 'chat_turn',
}
```

- **Threads view:** LangSmith groups traces into conversations by a `thread_id` metadata key, so each chat in the app appears as one thread. LangGraph already copies `configurable` values into trace metadata. The explicit `metadata` line does the same thing, and makes the grouping clear when reading the code.
- **Inside each trace:** `chat_node` and `set_chat_name` appear side by side, since they run at the same time. On a chat's first message, `set_chat_name` contains the title call. On later messages it returns immediately without calling the model.

## Deploying to Streamlit Community Cloud

1. Push the repo to GitHub.
2. Go to [share.streamlit.io](https://share.streamlit.io), click **Create app**, and choose this repo, the `main` branch and `ui.py` as the main file.
3. Under **Advanced settings**, choose a Python version, and paste your keys into **Secrets** in TOML format:

   ```toml
   GOOGLE_API_KEY = "your-gemini-api-key"
   LANGCHAIN_TRACING_V2 = "true"
   LANGCHAIN_API_KEY = "your-langsmith-api-key"
   LANGCHAIN_PROJECT = "LangChat"
   ```

   Streamlit makes top-level secrets available as environment variables, which is where the app reads its keys from. You don't need a `.env` file there.
4. Click **Deploy**.

### Before you share the link

- **Everyone shares one chat list.** There are no user accounts, and the sidebar shows every conversation in the database. Anyone with the link can read and continue anyone else's chats. Don't deploy it publicly if that's a problem.
- **Chats are not kept permanently.** Community Cloud doesn't keep local files when the app restarts or is redeployed, so `chatbot.db` is lost. For lasting storage, switch the checkpointer to a hosted database, such as LangGraph's Postgres checkpointer.
- **Usage is billed to your keys.** Every visitor's messages use your Gemini quota and LangSmith traces.

## Known limitations

- No user accounts: all conversations are visible to everyone using the same app.
- Chats can't be renamed or deleted from the app.
- `requirements.txt` has no version pins, and includes packages the app doesn't use (`langchain-openai`, `langchain-groq`, `langchain-community`). A future release of a dependency could break the app.
- If Gemini is overloaded, replies can be slow. The main model has no timeout set.
