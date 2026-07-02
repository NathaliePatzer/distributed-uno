# 🃏 Distributed Uno - API Server

The **UNO API** is a backend system designed for managing UNO card game matches. It features support for multiple application instances, a PostgreSQL database for data persistence, and Nginx for load balancing to ensure scalability.

## Architecture

The system utilizes a containerized architecture managed by Docker Compose. Nginx acts as a load balancer, distributing incoming client requests between multiple API instances, which all connect to a shared PostgreSQL database.

## Getting Started

To run the project locally, ensure you have **Docker** and **Docker Compose** installed on your machine.

### 1. Configuration

Create a `.env` file in the root directory of the project based on the required configuration:

```text
POSTGRES_USER=usuario
POSTGRES_PASSWORD=senha
POSTGRES_DB=uno
POSTGRES_PORT=5432
```

### 2. Running the Application

You can start all services (PostgreSQL, multiple API instances, and Nginx) using the following command:

```bash
docker compose up --build
```

To run the containers in the background, use the detached mode:

```bash
docker compose up -d --build
```

### 3. Accessing the API

Once the containers are running, the API will be accessible through the Nginx load balancer at:

`http://localhost:8000`

## Useful Commands

| Action | Command |
| --- | --- |
| **Stop and remove containers** | `docker compose down` |
| **Reset project (including volumes)** | `docker compose down -v` |
| **View all logs** | `docker compose logs` |
| **Scale API instances** | `docker compose up --scale api_1=3` |

Development is facilitated by volume mapping (`.:/app`), meaning changes made to your local code are automatically synchronized with the containers.


# 🃏 Distributed Uno - Terminal Client

The Python terminal client developed to interact with a Distributed Uno game API. With it, you can register, create new rooms, join existing matches, play cards, draw from the deck, yell UNO, and view the winners' leaderboard.

The project uses the `requests` library to handle HTTP communication with the backend server.

## 🚀 Features

* **Simple Authentication:** Register your player name and receive a unique ID.
* **Match Management:** Create a new match (as Room Owner) or join a match by entering its ID.
* **Real-Time Synchronization:** The game loop dynamically updates the table, top card, and opponents' card counts.
* **Game Actions:**
  * Play cards from your hand.
  * Choose the new color when playing wildcard cards.
  * Draw cards from the deck.
  * Yell UNO!
* **Leaderboard:** View the Top 10 players with the most wins.


## 💻 Prerequisites and Installation (Windows 11)

To run this script, you need to have Python installed on your machine and install the web communication library (`requests`). Follow the steps below:

### 1. How to install and verify Python
If you don't have Python installed on your Windows 11 yet, do the following:

1. Go to the official website: [python.org/downloads](https://www.python.org/downloads/)
2. Download the latest installer for Windows.
3. **VERY IMPORTANT:** When opening the installer, make sure to check the box at the bottom that says **"Add Python to PATH"**. This allows you to run Python from any folder in your terminal.
4. Click "Install Now" and wait for it to finish.

To verify if the installation was successful, open the Windows terminal (Command Prompt or PowerShell) and type:
```bash
python --version
```

If the installation was successful, you will see the installed Python version (e.g., Python 3.14.x).

### 2. How to install the requests library
With Python installed, you need to download the library responsible for communicating with the API. In the terminal, run the following command:

Windows:
```bash
py -m pip install requests
```

Linux:
```bash
pip install requests
```

## 🎮 How to run the game
With everything set up, open the Windows terminal, navigate to the folder where the client.py file is saved, and run the command below:

```bash
python client.py
```

Network Configuration (Notice)
By default, the script is configured to attempt a connection to the API at the local address:
BASE_URL = "http://localhost:8000"

If your API is hosted in the cloud or running on another port, remember to open the client.py file with a text editor and change the value of the BASE_URL variable in the first few lines of the code.

## 🕹️ Game Controls
When it's your turn, the terminal will display your hand with a numerical index next to each card (e.g., [0], [1]).

To play a card: Type the number corresponding to the card and press ENTER.

To draw a card: Type C and press ENTER.

To yell UNO: Type U and press ENTER.

# 📡 Endpoints Reference (API)

This document details all the endpoints consumed by `client.py` to communicate with the Distributed Uno server. 

The default base URL configured in the client is: `http://localhost:8000`

## 👤 Player Management

### `POST /jogadores`
* **Description:** Registers a new player on the server before entering any menu.
* **Request Body (JSON):**
  ```json
  {
    "nome": "string"
  }
  ```
Client Usage: Returns and stores the jogadorId for subsequent requests.

## 🎲 Match Management (Rooms)
### `POST /jogos`
* **Description:** Creates a new game room. The player who creates the room is automatically set as the "Room Owner".

* **Request Body (JSON):**

```json
{
  "jogadorId": "string"
}
```
Client Usage: Returns the gameId needed to invite other players.

### `POST /jogos/{game_id}/entrar`
* **Description:** Allows a player to join an existing room using the match ID.

* **Request Body (JSON):**

```json
{
  "jogadorId": "string"
}
```
### `POST /jogos/{game_id}/iniciar`
* **Description:** Starts the match. Only the "Room Owner" can trigger this endpoint when there are enough players in the room.

* **Request Body (JSON):**

```json
{
  "jogadorId": "string"
}
```
## 🔄 State Synchronization
### `GET /jogos/{game_id}/estado?jogadorId={player_id}`
* **Description:** Polling endpoint (continuous querying). Returns the complete and updated state of the match. The jogadorId query string is passed so the server returns only the card hand corresponding to that player.

Client Usage: Updates the terminal with the players, whose turn it is, the top card, and the user's current hand.

## 🕹️ Game Actions (Player's Turn)
### `POST /jogos/{game_id}/jogarCarta`
* **Description:** Plays a card from the player's hand to the table. If the card is a wildcard (CORINGA or MAIS_QUATRO), the corEscolhida parameter must be sent.

* **Request Body (JSON):**

```json
{
  "jogadorId": "string",
  "cartaId": "string",
  "corEscolhida": "string (optional - e.g.: AMARELO, AZUL, VERMELHO, VERDE)"
}
```
### `POST /jogos/{game_id}/comprar`
* **Description:** Action to draw a card from the deck when it is the player's turn.

* **Request Body (JSON):**

```json
{
  "jogadorId": "string"
}
```
### `POST /jogos/{game_id}/uno`
* **Description:** Action for the player to yell "UNO!" before playing their second-to-last card.

* **Request Body (JSON):**

```json
{
  "jogadorId": "string"
}
```
## 🏆 Leaderboard and Statistics
### `GET /leaderboard`
* **Description:** Returns the list of the top 10 server players based on the number of wins.

Client Usage: Displays a table in the terminal with the player's name and their respective number of wins.