import os
import contextlib
import threading
import time
from fastapi import FastAPI, Depends, Request, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from app.database import engine, Base, get_db, wait_for_db, SessionLocal, seed_uno_cards
from app.models import PlayerCreateReq, GameCreateReq, GameJoinReq, PlayCardReq, ContractResponse
from app.repositories import ServerRepository, PlayerRepository, GameRepository
from sqlalchemy.exc import IntegrityError, ProgrammingError
from pydantic import BaseModel

HOSTNAME = os.getenv("HOSTNAME", "localhost")
PORT = os.getenv("PORT", "8000")
SERVER_ID = f"srv-{HOSTNAME}"
HOST_ADDRESS = f"http://{HOSTNAME}:{PORT}"

# Create tables if they don't exist
wait_for_db()
try:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db_session:
        seed_uno_cards(db_session)
except (IntegrityError, ProgrammingError) as e:
    # If two instances try to create the tables at the exact same millisecond,
    # Postgres throws an IntegrityError. We can safely ignore it.
    print("Notice: Tables are already being created by another instance. Skipping...")
except Exception as e:
    print(f"An unexpected error occurred during table creation: {e}")

def heartbeat_worker():
    """Background thread to keep server alive and run leader election."""
    while True:
        try:
            with SessionLocal() as db:
                ServerRepository.pulse_and_check_leader(db, SERVER_ID, HOST_ADDRESS)
        except Exception as e:
            print(f"Heartbeat error: {e}")
        time.sleep(5)

@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Start heartbeat
    thread = threading.Thread(target=heartbeat_worker, daemon=True)
    thread.start()
    yield
    # Shutdown logic if needed

app = FastAPI(lifespan=lifespan)

def build_error(codigo: str, mensagem: str):
    """Helper to return the exact error format specified in the contract."""
    return JSONResponse(
        status_code=400,
        content={
            "sucesso": False,
            "erro": {
                "codigo": codigo,
                "mensagem": mensagem
            }
        }
    )

@app.get("/servidor", response_model=ContractResponse)
def get_servidor(db: Session = Depends(get_db)):
    leader_info = ServerRepository.pulse_and_check_leader(db, SERVER_ID, HOST_ADDRESS)
    return {
        "sucesso": True,
        "dados": {
            "servidorId": SERVER_ID,
            "nome": f"Servidor UNO - {HOSTNAME}",
            "versaoContrato": "1.1",
            "status": "ATIVO",
            "lider": leader_info["lider"],
            "enderecoLider": leader_info["enderecoLider"],
            "versaoEstadoAtual": 1 # To be updated dynamically based on DB
        }
    }

@app.post("/jogadores", response_model=ContractResponse)
def create_player(req: PlayerCreateReq, db: Session = Depends(get_db)):
    if not req.nome or len(req.nome) < 2:
        return build_error("NOME_INVALIDO", "Nome muito curto ou inválido.")
        
    try:
        player_id = PlayerRepository.create(db, req.nome)
        return {
            "sucesso": True,
            "mensagem": "Jogador criado com sucesso",
            "dados": {
                "jogadorId": player_id,
                "nome": req.nome
            }
        }
    except Exception:
        return build_error("ERRO_INTERNO", "Falha ao criar jogador.")

@app.post("/jogos", response_model=ContractResponse)
def create_game(req: GameCreateReq, db: Session = Depends(get_db)):
    try:
        game_id = GameRepository.create_game(db, req.jogadorId)
        return {
            "sucesso": True,
            "mensagem": "Jogo criado com sucesso",
            "dados": {
                "gameId": game_id,
                "status": "AGUARDANDO_JOGADORES"
            }
        }
    except ValueError as e:
        return build_error(str(e), "O jogador informado não existe.")

@app.get("/jogos", response_model=ContractResponse)
def list_games(db: Session = Depends(get_db)):
    """Retorna a lista de jogos disponíveis para entrada."""
    try:
        games_list = GameRepository.list_available_games(db)
        return {
            "sucesso": True,
            "dados": games_list
        }
    except Exception as e:
        return build_error("ERRO_INTERNO", f"Falha ao listar jogos: {str(e)}")

@app.post("/jogos/{game_id}/entrar", response_model=ContractResponse)
def join_game(game_id: str, req: GameJoinReq, db: Session = Depends(get_db)):
    print(f"DEBUG: Tentativa de entrar no jogo {game_id} pelo jogador {req.jogadorId}")
    result = GameRepository.join_game(db, game_id, req.jogadorId)
    
    if not result["sucesso"]:
        print(f"DEBUG: Erro ao entrar: {result['codigo']}") # Veja o log do docker
        return build_error(result["codigo"], "Erro ao entrar na partida.")
    
    return {
        "sucesso": True,
        "mensagem": "Jogador entrou na partida",
        "dados": {
            "gameId": game_id,
            "status": "AGUARDANDO_JOGADORES",
            "quantidadeJogadores": result["quantidadeJogadores"]
        }
    }

@app.get("/jogos/{game_id}/estado")
def get_game_state(game_id: str, jogadorId: str, db: Session = Depends(get_db)):
    """Consulta o estado visível da partida."""
    
    state = GameRepository.get_game_state_filtered(db, game_id, jogadorId)
    
    if not state:
        return build_error("JOGO_NAO_ENCONTRADO", "Partida não encontrada.")

    is_player = any(p["jogadorId"] == jogadorId for p in state["jogadores"])
    if not is_player:
        return build_error("JOGADOR_NAO_ENCONTRADO", "Você não está nesta partida.")

    return {
        "sucesso": True,
        "dados": state
    }

@app.post("/jogos/{game_id}/jogarCarta", response_model=ContractResponse)
def jogar_carta(game_id: str, req: PlayCardReq, db: Session = Depends(get_db)):
    """Realiza uma jogada validando as regras do UNO."""
    result = GameRepository.play_card(
        db, game_id, req.jogadorId, req.cartaId, req.corEscolhida
    )
    
    if not result["sucesso"]:
        return build_error(result["codigo"], "A jogada não pôde ser realizada.")
    
    # Prepara os dados básicos da resposta
    dados_resposta = {
        "gameId": game_id,
        "versaoEstado": result["versaoEstado"]
    }

    # Se a jogada finalizou o jogo, não buscamos o próximo jogador
    if result.get("status") == "FINALIZADO":
        dados_resposta["status"] = "FINALIZADO"
    else:
        # Jogo continua normalmente
        dados_resposta["proximoJogador"] = result["proximoJogador"]
        dados_resposta["corAtual"] = result["corAtual"]
    
    return {
        "sucesso": True,
        "mensagem": "Carta jogada com sucesso",
        "dados": dados_resposta
    }

@app.get("/leaderboard")
def get_leaderboard(db: Session = Depends(get_db)):
    from app.models import Player
    players = db.query(Player).order_by(Player.wins_count.desc()).limit(10).all()
    dados = [{"jogadorId": p.id, "nome": p.name, "vitorias": p.wins_count} for p in players]
    return {"sucesso": True, "dados": dados}

class GameAction(BaseModel):
    jogadorId: str

@app.post("/jogos/{game_id}/comprar", response_model=ContractResponse)
def comprar_carta(game_id: str, action: GameAction, db: Session = Depends(get_db)):
    result = GameRepository.draw_card(db, game_id, action.jogadorId)
    
    if not result.get("sucesso"):
        return build_error(result.get("codigo", "ERRO"), result.get("mensagem", "Erro ao comprar."))
        
    return {"sucesso": True, "mensagem": "Carta comprada"}


@app.post("/jogos/{game_id}/uno", response_model=ContractResponse)
def gritar_uno(game_id: str, action: GameAction, db: Session = Depends(get_db)):
    result = GameRepository.call_uno(db, game_id, action.jogadorId)
    
    if not result.get("sucesso"):
        return build_error(result.get("codigo", "ERRO"), result.get("mensagem", "Erro ao gritar UNO."))
        
    return {"sucesso": True, "mensagem": "UNO gritado!"}

@app.post("/jogos/{game_id}/bater", response_model=ContractResponse)
def bater(game_id: str, action: GameAction, db: Session = Depends(get_db)):
    """
    Endpoint para confirmar a vitória do jogador.
    """
    result = GameRepository.bater(db, game_id, action.jogadorId)
    
    if not result["sucesso"]:
        return build_error(result["codigo"], "Erro ao tentar bater.")

    return {
        "sucesso": True,
        "mensagem": "Jogador bateu",
        "dados": {
            "vencedor": result["vencedor"],
            "status": "FINALIZADO"
        }
    }

@app.post("/jogos/{game_id}/iniciar", response_model=ContractResponse)
def iniciar_jogo(game_id: str, action: GameAction, db: Session = Depends(get_db)):
    """
    Endpoint customizado para inicializar a partida e distribuir as cartas.
    """
    result = GameRepository.start_game(db, game_id, action.jogadorId)
    
    if not result.get("sucesso"):
        return build_error(
            result.get("codigo", "ERRO_INTERNO"), 
            result.get("mensagem", "Não foi possível iniciar o jogo.")
        )
    
    return {
        "sucesso": True,
        "mensagem": "Partida iniciada com sucesso!",
        "dados": {
            "gameId": game_id,
            "status": "EM_ANDAMENTO"
        }
    }

@app.get("/jogos/{game_id}/eventos", response_model=ContractResponse)
def get_eventos(game_id: str, desde: int = 0, db: Session = Depends(get_db)):
    """
    Retorna os eventos da partida a partir da sequência informada.
    """
    try:
        result = GameRepository.get_events(db, game_id, desde)
        
        if not result["sucesso"]:
            return build_error(result["codigo"], "Não foi possível buscar os eventos.")
            
        return {
            "sucesso": True,
            "dados": result["dados"]
        }
    except Exception as e:
        return build_error("ERRO_INTERNO", f"Falha ao buscar eventos: {str(e)}")