import uuid
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import select, update, asc, func
from app.models import Game, Card, GameCardState, GamePlayer, GameEvent, ServerNode, Player
import random

class ServerRepository:
    @staticmethod
    def pulse_and_check_leader(db: Session, server_id: str, host_address: str) -> dict:
        """Handles heartbeat and simple leader election via database lock."""
        now = datetime.utcnow()
        timeout_threshold = now - timedelta(seconds=10)
        
        # Upsert current server node
        node = db.query(ServerNode).filter(ServerNode.id == server_id).first()
        if not node:
            node = ServerNode(id=server_id, host_address=host_address, is_leader=False, last_heartbeat=now)
            db.add(node)
        else:
            node.last_heartbeat = now
        db.commit()

        # Check for dead leader
        current_leader = db.query(ServerNode).filter(ServerNode.is_leader == True).first()
        
        if not current_leader or current_leader.last_heartbeat < timeout_threshold:
            # Elect self if no leader or leader is dead
            if current_leader:
                current_leader.is_leader = False
            node.is_leader = True
            db.commit()
            return {"lider": True, "enderecoLider": node.host_address}
        
        return {"lider": node.is_leader, "enderecoLider": current_leader.host_address}

class PlayerRepository:
    @staticmethod
    def create(db: Session, name: str) -> str:
        new_id = f"jogador-{str(uuid.uuid4())[:8]}"
        player = Player(id=new_id, name=name)
        db.add(player)
        db.commit()
        return new_id

class GameRepository:
    @staticmethod
    def create_game(db: Session, player_id: str) -> str:
        player = db.query(Player).filter(Player.id == player_id).first()
        if not player:
            raise ValueError("JOGADOR_NAO_ENCONTRADO")
            
        game_id = f"jogo-{str(uuid.uuid4())[:8]}"
        game = Game(id=game_id, status="AGUARDANDO_JOGADORES", player_count=1)
        db.add(game)

        new_player = GamePlayer(
            game_id=game_id, 
            player_id=player_id, 
            turn_order=0
        )
        db.add(new_player)
        
        db.commit()
        return game_id
    
    @staticmethod
    def list_available_games(db: Session) -> list:
        """Busca todas as partidas com status AGUARDANDO_JOGADORES."""
        games = db.query(Game).filter(Game.status == "AGUARDANDO_JOGADORES").all()
        
        results = []
        for game in games:
            results.append({
                "gameId": game.id,
                "status": game.status,
                "quantidadeJogadores": game.player_count,
                "maxJogadores": game.max_players
            })
        return results
    
    @staticmethod
    def _get_next_player(db: Session, game: Game, steps: int = 1) -> str:
        """
        Calculates the next player ID based on current turn direction and steps to jump.
        steps=1 -> regular next player
        steps=2 -> skip next player (used by PULAR, +2, +4)
        """
        # Fetch all active players in the game ordered by their seat (turn_order)
        players = db.query(GamePlayer).filter(
            GamePlayer.game_id == game.id
        ).order_by(asc(GamePlayer.turn_order)).all()

        if not players:
            return None

        # Find current player index
        current_idx = 0
        for idx, gp in enumerate(players):
            if gp.player_id == game.current_player_id:
                current_idx = idx
                break

        # Calculate direction sign (Clockwise = +1, Counter-Clockwise = -1)
        direction = 1 if game.turn_direction == "HORARIO" else -1
        
        # Calculate new index using modulo arithmetic for circular list
        total_players = len(players)
        next_idx = (current_idx + (direction * steps)) % total_players
        
        return players[next_idx].player_id

    @staticmethod
    def draw_card(db: Session, game_id: str, player_id: str) -> dict:
        game = db.query(Game).filter(Game.id == game_id).first()
        if not game or game.current_player_id != player_id:
            return {"sucesso": False, "codigo": "NAO_E_SUA_VEZ"}

        GameRepository._check_and_apply_uno_penalty(db, game)
        GameRepository._draw_cards_for_player(db, game_id, player_id, count=1)

        next_player_id = GameRepository._get_next_player(db, game, steps=1)
        game.current_player_id = next_player_id
        game.state_version += 1
        
        db.commit()
        return {"sucesso": True, "mensagem": "Carta comprada."}
    
    @staticmethod
    def play_card(db: Session, game_id: str, player_id: str, card_id: str, chosen_color: str = None) -> dict:
        """
        Executes a play, applies special card effects, and advances turn.
        """
        # 1. Fetch game and validate state
        game = db.query(Game).filter(Game.id == game_id).first()
        if not game:
            return {"sucesso": False, "codigo": "JOGO_NAO_ENCONTRADO"}
            
        if game.status != "EM_ANDAMENTO":
            return {"sucesso": False, "codigo": "JOGO_FINALIZADO"}

        if game.current_player_id != player_id:
            return {"sucesso": False, "codigo": "NAO_E_SUA_VEZ"}
        
        GameRepository._check_and_apply_uno_penalty(db, game)

        # 2. Validate if player actually owns the card in HAND
        card_in_hand = db.query(GameCardState).filter(
            GameCardState.game_id == game_id,
            GameCardState.player_id == player_id,
            GameCardState.card_id == card_id,
            GameCardState.location == 'HAND'
        ).first()

        if not card_in_hand:
            return {"sucesso": False, "codigo": "CARTA_NAO_ENCONTRADA"}

        # 3. Fetch card definitions (played card and current table color/card)
        played_card = db.query(Card).filter(Card.id == card_id).first()
        top_card_state = db.query(GameCardState).filter(
            GameCardState.game_id == game_id,
            GameCardState.location == 'DISCARD'
        ).order_by(GameCardState.updated_at.desc()).first()
        
        top_card = db.query(Card).filter(Card.id == top_card_state.card_id).first() if top_card_state else None

        # 4. Check Play Compatibility (Color, Value/Symbol, or Wildcard)
        is_wild = played_card.card_type in ["CORINGA", "MAIS_QUATRO"]
        is_compatible = (
            is_wild or 
            played_card.color == game.current_color or 
            (top_card and played_card.value and played_card.value == top_card.value) or
            (top_card and played_card.card_type != "NUMERICA" and played_card.card_type == top_card.card_type)
        )

        if not is_compatible:
            return {"sucesso": False, "codigo": "JOGADA_INVALIDA"}

        if is_wild and not chosen_color:
            return {"sucesso": False, "codigo": "COR_OBRIGATORIA"}

        card_in_hand.location = 'DISCARD'
        card_in_hand.player_id = None
        
        current_player_state = db.query(GamePlayer).filter(
            GamePlayer.game_id == game_id,
            GamePlayer.player_id == player_id
        ).first()
        current_player_state.card_count -= 1

        if current_player_state.card_count == 0:
            # Chama automaticamente a lógica de vitória que já temos pronta
            GameRepository.bater(db, game_id, player_id)
            # Retorna o status de finalizado para o cliente parar o loop
            return {
                "sucesso": True,
                "versaoEstado": game.state_version,
                "status": "FINALIZADO"
            }

        game.current_color = chosen_color if is_wild else played_card.color

        steps_to_jump = 1

        if played_card.card_type == "INVERTER":
            # Rule: In a 2-player game, INVERTER acts exactly like PULAR
            if game.player_count == 2:
                steps_to_jump = 2
            else:
                game.turn_direction = "ANTI_HORARIO" if game.turn_direction == "HORARIO" else "HORARIO"
                steps_to_jump = 1

        elif played_card.card_type == "PULAR":
            steps_to_jump = 2

        elif played_card.card_type == "MAIS_DOIS":
            # Rule: Next player draws 2 cards AND loses turn
            target_victim_id = GameRepository._get_next_player(db, game, steps=1)
            GameRepository._draw_cards_for_player(db, game_id, target_victim_id, count=2)
            steps_to_jump = 2

        elif played_card.card_type == "MAIS_QUATRO":
            # Rule: Next player draws 4 cards AND loses turn
            target_victim_id = GameRepository._get_next_player(db, game, steps=1)
            GameRepository._draw_cards_for_player(db, game_id, target_victim_id, count=4)
            steps_to_jump = 2

        # 7. Advance turn to the calculated next player
        next_player_id = GameRepository._get_next_player(db, game, steps=steps_to_jump)
        game.current_player_id = next_player_id
        game.state_version += 1

        nome_jogador = db.query(Player).get(player_id).name
        GameRepository.log_event(
            db=db,
            game_id=game_id,
            event_type="CARTA_JOGADA",
            player_id=player_id,
            message=f"{nome_jogador} jogou uma carta",
            state_version=game.state_version
        )

        # Commit all state changes atomically
        try:
            db.commit()
            return {
                "sucesso": True,
                "versaoEstado": game.state_version,
                "proximoJogador": game.current_player_id,
                "corAtual": game.current_color
            }
        except Exception as e:
            db.rollback()
            return {"sucesso": False, "codigo": "ERRO_INTERNO"}

    @staticmethod
    def draw_card(db: Session, game_id: str, player_id: str) -> dict:
        """
        Retira uma carta do deck e adiciona à mão do jogador, passando a vez.
        """
        # 1. Validar estado do jogo e turno
        game = db.query(Game).filter(Game.id == game_id).first()
        if not game:
            return {"sucesso": False, "codigo": "JOGO_NAO_ENCONTRADO"}
            
        if game.status != "EM_ANDAMENTO":
            return {"sucesso": False, "codigo": "JOGO_FINALIZADO"}

        if game.current_player_id != player_id:
            return {"sucesso": False, "codigo": "NAO_E_SUA_VEZ"}

        # Aplica a fiscalização do UNO antes de prosseguir
        GameRepository._check_and_apply_uno_penalty(db, game)

        # 2. Buscar a carta do topo do DECK
        card_in_deck = db.query(GameCardState).filter(
            GameCardState.game_id == game_id,
            GameCardState.location == 'DECK'
        ).first()

        if not card_in_deck:
            return {"sucesso": False, "codigo": "DECK_VAZIO", "mensagem": "Não há mais cartas para comprar."}

        # 3. Mover a carta para a mão do jogador
        card_in_deck.location = 'HAND'
        card_in_deck.player_id = player_id

        # 4. Atualizar o jogador
        player_state = db.query(GamePlayer).filter(
            GamePlayer.game_id == game_id,
            GamePlayer.player_id == player_id
        ).first()
        
        player_state.card_count += 1
        player_state.called_uno = False

        # 5. Avançar o turno automaticamente
        next_player_id = GameRepository._get_next_player(db, game, steps=1)
        game.current_player_id = next_player_id
        game.state_version += 1

        # 6. Gravar Evento
        nome_jogador = db.query(Player).get(player_id).name
        GameRepository.log_event(
            db=db,
            game_id=game_id,
            event_type="CARTA_COMPRADA",
            player_id=player_id,
            message=f"{nome_jogador} comprou uma carta e passou a vez.",
            state_version=game.state_version
        )

        try:
            db.commit()
            return {"sucesso": True, "mensagem": "Carta comprada com sucesso."}
        except Exception:
            db.rollback()
            return {"sucesso": False, "codigo": "ERRO_INTERNO"}

    @staticmethod
    def call_uno(db: Session, game_id: str, player_id: str) -> dict:
        """
        Registra que o jogador gritou UNO.
        """
        player_state = db.query(GamePlayer).filter(
            GamePlayer.game_id == game_id,
            GamePlayer.player_id == player_id
        ).first()

        if not player_state:
            return {"sucesso": False, "codigo": "JOGADOR_NAO_ENCONTRADO"}

        if player_state.card_count > 2:
            return {"sucesso": False, "codigo": "MUITAS_CARTAS", "mensagem": "Você não pode gritar UNO com mais de 2 cartas."}

        player_state.called_uno = True
        
        game = db.query(Game).filter(Game.id == game_id).first()
        game.state_version += 1

        nome_jogador = db.query(Player).get(player_id).name
        GameRepository.log_event(
            db=db,
            game_id=game_id,
            event_type="UNO_CHAMADO",
            player_id=player_id,
            message=f"{nome_jogador} gritou UNO!",
            state_version=game.state_version
        )
        
        try:
            db.commit()
            return {"sucesso": True}
        except Exception:
            db.rollback()
            return {"sucesso": False, "codigo": "ERRO_INTERNO"}

    @staticmethod
    def get_game_state_filtered(db: Session, game_id: str, player_id: str) -> dict:
        game = db.query(Game).filter(Game.id == game_id).first()
        if not game:
            return None

        # Busca a mão do jogador atual
        my_hand = db.query(Card).join(GameCardState).filter(
            GameCardState.game_id == game_id,
            GameCardState.player_id == player_id,
            GameCardState.location == 'HAND'
        ).all()

        players_info = db.query(GamePlayer).filter(GamePlayer.game_id == game_id).all()
        
        jogadores_data = []
        for p in players_info:
            nome = db.query(Player).get(p.player_id).name
            jogadores_data.append({
                "jogadorId": p.player_id,
                "nome": nome,
                "quantidadeCartas": p.card_count,
                "chamouUno": p.called_uno
            })

        carta_topo_dict = None
        if game.status == "EM_ANDAMENTO":
            # Pega a última carta que foi movida para o DISCARD (ordenado pela data de atualização)
            top_card_state = db.query(GameCardState).filter(
                GameCardState.game_id == game_id,
                GameCardState.location == 'DISCARD'
            ).order_by(GameCardState.updated_at.desc()).first()

            if top_card_state:
                top_card = db.query(Card).filter(Card.id == top_card_state.card_id).first()
                if top_card:
                    carta_topo_dict = {
                        "id": top_card.id,
                        "cor": top_card.color,
                        "tipo": top_card.card_type,
                        "valor": top_card.value
                    }

        return {
            "gameId": game.id,
            "status": game.status,
            "versaoEstado": game.state_version,
            "jogadorDaVez": game.current_player_id,
            "sentido": game.turn_direction,
            "corAtual": game.current_color,
            "cartaTopo": carta_topo_dict,
            "minhaMao": [{"id": c.id, "cor": c.color, "tipo": c.card_type, "valor": c.value} for c in my_hand],
            "jogadores": jogadores_data
        }
    
    @staticmethod
    def join_game(db: Session, game_id: str, player_id: str) -> dict:
        # 1. Busca o jogo para validar status e lotação
        game = db.query(Game).filter(Game.id == game_id).first()
        if not game:
            return {"sucesso": False, "codigo": "JOGO_NAO_ENCONTRADO"}
        
        if game.status == "JOGO_JA_INICIADO": # Assumindo mapeamento do status
            return {"sucesso": False, "codigo": "JOGO_JA_INICIADO"}
        
        if game.player_count >= game.max_players:
            return {"sucesso": False, "codigo": "JOGO_CHEIO"}
        
        # 2. Verifica se o jogador existe
        player = db.query(Player).filter(Player.id == player_id).first()
        if not player:
            return {"sucesso": False, "codigo": "JOGADOR_NAO_ENCONTRADO"}

        # 3. Insere o jogador e atualiza o contador
        try:
            new_player = GamePlayer(
                game_id=game_id, 
                player_id=player_id, 
                turn_order=game.player_count
            )
            game.player_count += 1
            db.add(new_player)

            nome_jogador = db.query(Player).get(player_id).name
            GameRepository.log_event(
                db=db,
                game_id=game_id,
                event_type="JOGADOR_ENTROU",
                player_id=player_id,
                message=f"{nome_jogador} entrou na partida.",
                state_version=game.state_version
            )
            db.commit()
            return {"sucesso": True, "quantidadeJogadores": game.player_count}
        except Exception:
            return {"sucesso": False, "codigo": "ERRO_INTERNO"}
    
    @staticmethod
    def bater(db: Session, game_id: str, player_id: str) -> dict:
        """
        Confirma a vitória do jogador caso ele não tenha mais cartas[cite: 354, 439, 861].
        """
        # 1. Validar se o jogo existe e não foi finalizado
        game = db.query(Game).filter(Game.id == game_id).first()
        if not game:
            return {"sucesso": False, "codigo": "JOGO_NAO_ENCONTRADO"}
            
        if game.status == "FINALIZADO":
            return {"sucesso": False, "codigo": "JOGO_FINALIZADO"}

        # 2. Validar se o jogador está na partida
        game_player = db.query(GamePlayer).filter(
            GamePlayer.game_id == game_id,
            GamePlayer.player_id == player_id
        ).first()
        
        if not game_player:
            return {"sucesso": False, "codigo": "JOGADOR_NAO_ENCONTRADO"}

        # 3. Validar se o jogador realmente zerou a mão
        if game_player.card_count > 0:
            return {"sucesso": False, "codigo": "JOGADOR_AINDA_TEM_CARTAS"}

        # 4. Consolidar a vitória e encerrar a partida
        game.status = "FINALIZADO"
        game.winner_id = player_id
        game.state_version += 1

        # 5. Incrementar o contador de vitórias do jogador (Leaderboard)
        player = db.query(Player).filter(Player.id == player_id).first()
        if player:
            player.wins_count += 1

        GameRepository.log_event(
            db=db,
            game_id=game_id,
            event_type="JOGADOR_BATEU",
            player_id=player_id,
            message=f"{player.name} bateu e venceu o jogo!",
            state_version=game.state_version
        )
        
        GameRepository.log_event(
            db=db,
            game_id=game_id,
            event_type="JOGO_FINALIZADO",
            player_id=None,
            message="A partida foi finalizada.",
            state_version=game.state_version
        )

        try:
            db.commit()
            return {"sucesso": True, "vencedor": player_id}
        except Exception:
            db.rollback()
            return {"sucesso": False, "codigo": "ERRO_INTERNO"}
        
    @staticmethod
    def start_game(db: Session, game_id: str, player_id: str) -> dict:
        """
        Inicializa a partida, distribui cartas e define o primeiro a jogar.
        """
        # 1. Valida se o jogo existe e está aguardando
        game = db.query(Game).filter(Game.id == game_id).first()
        if not game:
            return {"sucesso": False, "codigo": "JOGO_NAO_ENCONTRADO"}
            
        if game.status != "AGUARDANDO_JOGADORES":
            return {"sucesso": False, "codigo": "JOGO_JA_INICIADO"}

        # 2. Valida a quantidade mínima de jogadores exigida pelo escopo [cite: 809]
        if game.player_count < 2:
            return {"sucesso": False, "codigo": "JOGADORES_INSUFICIENTES", "mensagem": "Mínimo de 2 jogadores necessário."}

        # 3. Busca todas as cartas cadastradas no banco (o deck padrão do UNO)
        all_cards = db.query(Card).all()
        if not all_cards:
            return {"sucesso": False, "codigo": "ERRO_INTERNO", "mensagem": "Cartas não cadastradas no banco de dados."}

        # Embaralha as cartas
        random.shuffle(all_cards)
        
        # 4. Busca os jogadores ordenados por ordem de entrada
        players = db.query(GamePlayer).filter(
            GamePlayer.game_id == game_id
        ).order_by(GamePlayer.turn_order).all()

        card_idx = 0
        
        # 5. Distribui 7 cartas para a mão (HAND) de cada jogador
        for p in players:
            for _ in range(7):
                c = all_cards[card_idx]
                state = GameCardState(
                    game_id=game_id, 
                    card_id=c.id, 
                    location='HAND', 
                    player_id=p.player_id
                )
                db.add(state)
                card_idx += 1
            p.card_count = 7

        # 6. Define a carta do topo (DISCARD). 
        # Vamos procurar a primeira carta numérica no restante do baralho para evitar começar com Coringa ou +4.
        first_card = None
        deck_order = 0
        
        while card_idx < len(all_cards):
            c = all_cards[card_idx]
            if not first_card and c.card_type == "NUMERICA":
                first_card = c
                state = GameCardState(game_id=game_id, card_id=c.id, location='DISCARD')
                db.add(state)
            else:
                # O restante vai para o monte de compra (DECK)
                state = GameCardState(game_id=game_id, card_id=c.id, location='DECK', deck_order=deck_order)
                db.add(state)
                deck_order += 1
            card_idx += 1

        # 7. Atualiza o status geral do jogo [cite: 37, 788]
        game.status = "EM_ANDAMENTO"
        game.current_player_id = players[0].player_id
        game.current_color = first_card.color
        game.turn_direction = "HORARIO"
        game.state_version += 1

        GameRepository.log_event(
            db=db,
            game_id=game_id,
            event_type="JOGO_INICIADO",
            player_id=player_id, # O jogador que deu o "start"
            message="A partida foi iniciada e as cartas foram distribuídas.",
            state_version=game.state_version
        )

        try:
            db.commit()
            return {"sucesso": True}
        except Exception:
            db.rollback()
            return {"sucesso": False, "codigo": "ERRO_INTERNO", "mensagem": "Falha ao gravar estado inicial."}
        
    @staticmethod
    def get_events(db: Session, game_id: str, desde: int) -> dict:
        """
        Busca os eventos de uma partida filtrando a partir de uma sequência inicial.
        """
        game = db.query(Game).filter(Game.id == game_id).first()
        if not game:
            return {"sucesso": False, "codigo": "JOGO_NAO_ENCONTRADO"} # [cite: 397]

        # Busca eventos com sequência maior que o parâmetro 'desde'
        events = db.query(GameEvent).filter(
            GameEvent.game_id == game_id,
            GameEvent.sequence > desde
        ).order_by(GameEvent.sequence.asc()).all()

        dados = []
        for ev in events:
            dados.append({
                "sequencia": ev.sequence,
                "tipo": ev.type,
                "jogadorId": ev.player_id,
                "mensagem": ev.message,
                "versaoEstado": ev.state_version
            })

        return {"sucesso": True, "dados": dados}

    @staticmethod
    def log_event(db: Session, game_id: str, event_type: str, player_id: str, message: str, state_version: int):
        """
        Método auxiliar para gravar um novo evento no banco de dados.
        Ele não faz db.commit() propositalmente para ser executado dentro da transação principal.
        """
        max_seq = db.query(func.max(GameEvent.sequence)).filter(GameEvent.game_id == game_id).scalar() or 0
        
        new_event = GameEvent(
            game_id=game_id,
            sequence=max_seq + 1,
            type=event_type,
            player_id=player_id,
            message=message,
            state_version=state_version
        )
        db.add(new_event)

    @staticmethod
    def _check_and_apply_uno_penalty(db: Session, game: Game):
        """
        Verifica se algum jogador que já passou a vez ficou com 1 carta e esqueceu de gritar UNO.
        Aplica 2 cartas de penalidade e gera o evento.
        """
        # Busca jogadores com 1 carta que não chamaram UNO
        esquecidos = db.query(GamePlayer).filter(
            GamePlayer.game_id == game.id,
            GamePlayer.card_count == 1,
            GamePlayer.called_uno == False
        ).all()

        for p in esquecidos:
            # Só penaliza se o turno do jogador já acabou 
            # (Isso dá a chance de ele usar o endpoint /uno logo após jogar a carta)
            if p.player_id != game.current_player_id:
                # 1. Compra 2 cartas do deck para o jogador infrator
                GameRepository._draw_cards_for_player(db, game.id, p.player_id, count=2)
                
                # 2. Incrementa a versão do estado para os clientes atualizarem
                game.state_version += 1
                
                # 3. Registra o evento de penalidade
                nome_jogador = db.query(Player).get(p.player_id).name
                GameRepository.log_event(
                    db=db,
                    game_id=game.id,
                    event_type="PENALIDADE_UNO",
                    player_id=p.player_id,
                    message=f"{nome_jogador} esqueceu de gritar UNO e comprou 2 cartas de penalidade.",
                    state_version=game.state_version
                )

    @staticmethod
    def _draw_cards_for_player(db: Session, game_id: str, target_player_id: str, count: int):
        """
        Retira uma quantidade específica de cartas do DECK e as adiciona à mão (HAND) do jogador alvo.
        Utilizado por cartas +2, +4 e penalidades de UNO.
        """
        # Busca as primeiras 'count' cartas disponíveis no DECK (usando deck_order como critério)
        cards_to_draw = db.query(GameCardState).filter(
            GameCardState.game_id == game_id,
            GameCardState.location == 'DECK'
        ).order_by(GameCardState.deck_order.asc()).limit(count).all()

        # Atualiza a localização e o dono das cartas sorteadas
        for card_state in cards_to_draw:
            card_state.location = 'HAND'
            card_state.player_id = target_player_id
            card_state.deck_order = 0  # Reseta a ordem pois não está mais no deck

        # Atualiza o contador de cartas do jogador no banco
        player_state = db.query(GamePlayer).filter(
            GamePlayer.game_id == game_id,
            GamePlayer.player_id == target_player_id
        ).first()
        
        if player_state:
            player_state.card_count += len(cards_to_draw)
            # Regra: se o jogador foi forçado a comprar, ele perde o status de UNO chamado
            player_state.called_uno = False 

        # Força a sincronização com o banco para evitar erros de concorrência
        db.flush()