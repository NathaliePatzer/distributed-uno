import os
import time
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL")

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    """Dependency to yield a database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def wait_for_db():
    """Waits for the database to be ready before proceeding."""
    retries = 15
    while retries > 0:
        try:
            with engine.connect() as conn:
                return
        except Exception:
            retries -= 1
            print(f"Waiting for database... ({retries} retries left)")
            time.sleep(2)
    raise Exception("Database connection failed.")

def seed_uno_cards(db):
    from app.models import Card
    
    # Verifica se já existem cartas para evitar duplicidade
    if db.query(Card).first():
        print("Aviso: As cartas já estão populadas no banco de dados.")
        return

    cores_normais = ["AMARELO", "AZUL", "VERMELHO", "VERDE"]
    tipos_acao = ["PULAR", "INVERTER", "MAIS_DOIS"]
    
    cartas_para_inserir = []
    contador = 1

    def gerar_id():
        nonlocal contador
        card_id = f"carta-{contador:03d}"
        contador += 1
        return card_id

    # 1. Cartas Coloridas (100 cartas no total)
    for cor in cores_normais:
        # Um ZERO por cor
        cartas_para_inserir.append(Card(id=gerar_id(), color=cor, card_type="NUMERICA", value="0"))
        
        # Dois de cada número de 1 a 9 por cor
        for valor in range(1, 10):
            cartas_para_inserir.append(Card(id=gerar_id(), color=cor, card_type="NUMERICA", value=str(valor)))
            cartas_para_inserir.append(Card(id=gerar_id(), color=cor, card_type="NUMERICA", value=str(valor)))
        
        # Duas cartas de cada ação por cor
        for tipo in tipos_acao:
            cartas_para_inserir.append(Card(id=gerar_id(), color=cor, card_type=tipo, value=None))
            cartas_para_inserir.append(Card(id=gerar_id(), color=cor, card_type=tipo, value=None))

    # 2. Cartas Pretas Especiais (8 cartas no total)
    for _ in range(4):
        # 4 Coringas
        cartas_para_inserir.append(Card(id=gerar_id(), color="PRETO", card_type="CORINGA", value=None))
        # 4 Mais Quatro
        cartas_para_inserir.append(Card(id=gerar_id(), color="PRETO", card_type="MAIS_QUATRO", value=None))

    # Salva todas as 108 cartas no banco de dados de uma vez de forma performática
    db.bulk_save_objects(cartas_para_inserir)
    db.commit()
    print(f"Sucesso: {len(cartas_para_inserir)} cartas originais do UNO inseridas no banco!")