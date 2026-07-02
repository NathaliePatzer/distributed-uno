from datetime import datetime
from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from app.database import Base
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any

# ==========================================
# ORM MODELS (Database - English)
# ==========================================

class ServerNode(Base):
    __tablename__ = "server_nodes"
    id = Column(String(50), primary_key=True)
    host_address = Column(String(100), nullable=False)
    is_leader = Column(Boolean, default=False)
    last_heartbeat = Column(DateTime, default=datetime.utcnow)

class Player(Base):
    __tablename__ = "players"
    id = Column(String(50), primary_key=True)
    name = Column(String(100), nullable=False)
    wins_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)

class Game(Base):
    __tablename__ = "games"
    id = Column(String(50), primary_key=True)
    status = Column(String(50), default="AGUARDANDO_JOGADORES")
    state_version = Column(Integer, default=1)
    max_players = Column(Integer, default=4)
    player_count = Column(Integer, default=0)
    current_player_id = Column(String(50), ForeignKey("players.id"))
    turn_direction = Column(String(20), default="HORARIO")
    current_color = Column(String(20), nullable=True)
    winner_id = Column(String(50), ForeignKey("players.id"), nullable=True)

class Card(Base):
    __tablename__ = "cards"
    id = Column(String(50), primary_key=True)
    color = Column(String(20), nullable=False) # AMARELO, AZUL, VERMELHO, VERDE, PRETO
    card_type = Column(String(20), nullable=False) # NUMERICA, PULAR, INVERTER, MAIS_DOIS, CORINGA, MAIS_QUATRO
    value = Column(String(10), nullable=True) # 0-9 or None

class GamePlayer(Base):
    __tablename__ = "game_players"
    game_id = Column(String(50), ForeignKey("games.id", ondelete="CASCADE"), primary_key=True)
    player_id = Column(String(50), ForeignKey("players.id", ondelete="CASCADE"), primary_key=True)
    turn_order = Column(Integer, nullable=False)
    card_count = Column(Integer, default=0, nullable=False)
    called_uno = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class GameCardState(Base):
    __tablename__ = "game_card_states"
    id = Column(Integer, primary_key=True, autoincrement=True)
    game_id = Column(String(50), ForeignKey("games.id", ondelete="CASCADE"))
    card_id = Column(String(50), ForeignKey("cards.id", ondelete="CASCADE"))
    location = Column(String(50), nullable=False) # DECK, HAND, DISCARD
    player_id = Column(String(50), ForeignKey("players.id", ondelete="CASCADE"), nullable=True)
    deck_order = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class GameEvent(Base):
    __tablename__ = "game_events"
    id = Column(Integer, primary_key=True, autoincrement=True)
    game_id = Column(String(50), ForeignKey("games.id", ondelete="CASCADE"))
    sequence = Column(Integer, nullable=False)
    type = Column(String(50), nullable=False)
    player_id = Column(String(50), ForeignKey("players.id", ondelete="SET NULL"), nullable=True)
    message = Column(Text, nullable=False)
    state_version = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

# ==========================================
# PYDANTIC SCHEMAS (API Contract - Portuguese)
# ==========================================

class ContractResponse(BaseModel):
    sucesso: bool
    mensagem: Optional[str] = None
    dados: Optional[Dict[str, Any]] = None
    erro: Optional[Dict[str, str]] = None

class PlayerCreateReq(BaseModel):
    nome: str

class GameCreateReq(BaseModel):
    jogadorId: str

class GameJoinReq(BaseModel):
    jogadorId: str

class PlayCardReq(BaseModel):
    jogadorId: str
    cartaId: str
    corEscolhida: Optional[str] = None