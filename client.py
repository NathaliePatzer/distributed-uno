import os
import time
import requests
import sys

# Define the API URL. Adjust the port if your Nginx/FastAPI is running on a different one.
BASE_URL = "http://localhost:8000"

class UnoClient:
    def __init__(self):
        self.player_id = None
        self.player_name = None
        self.game_id = None
        self.is_owner = False

    def clear_screen(self):
        """Clears the terminal screen."""
        os.system('cls' if os.name == 'nt' else 'clear')

    def authenticate(self):
        """Prompts for the user's name and registers them on the server."""
        self.clear_screen()
        print("="*30)
        print(" BEM-VINDO AO UNO DISTRIBUÍDO ")
        print("="*30)
        
        while not self.player_name:
            self.player_name = input("\nDigite seu nome para começar: ").strip()

        print(f"\nConectando ao servidor e registrando {self.player_name}...")
        
        try:
            response = requests.post(f"{BASE_URL}/jogadores", json={"nome": self.player_name})
            data = response.json()
            
            if data.get("sucesso"):
                self.player_id = data["dados"]["jogadorId"]
                print(f"Sucesso! Seu ID de jogador é: {self.player_id}")
                time.sleep(2)
            else:
                print(f"Erro ao registrar: {data.get('erro', {}).get('mensagem')}")
                sys.exit(1)
        except requests.exceptions.ConnectionError:
            print(f"Erro: Não foi possível conectar ao servidor em {BASE_URL}")
            sys.exit(1)

    def main_menu(self):
        """Displays the main menu to create or join a game."""
        while True:
            self.clear_screen()
            print("="*30)
            print(" MENU PRINCIPAL ")
            print("="*30)
            print("1. Criar novo jogo")
            print("2. Entrar em um jogo existente")
            print("3. Ver Leaderboard")
            print("4. Sair")
            
            choice = input("\nEscolha uma opção: ").strip()
            
            if choice == "1":
                self.create_game()
            elif choice == "2":
                self.join_game()
            elif choice == "3":
                self.show_leaderboard()
            elif choice == "4":
                print("Saindo...")
                sys.exit(0)

    def create_game(self):
        """Requests the server to create a new game."""
        print("\nCriando jogo...")
        response = requests.post(f"{BASE_URL}/jogos", json={"jogadorId": self.player_id})
        data = response.json()
        if data.get("sucesso"):
            self.game_id = data["dados"]["gameId"]
            self.is_owner = True
            print(f"Jogo criado! O ID da partida é: {self.game_id}")
            print("Compartilhe este ID com seus amigos.")
            time.sleep(2)
            self.game_loop()
        else:
            print(f"Erro ao criar jogo: {data.get('erro', {}).get('mensagem')}")
            time.sleep(2)

    def join_game(self):
        """Allows the user to input a Game ID and join it."""
        print("\n")
        game_id = input("Digite o ID da partida (ex: jogo-xxx): ").strip()
        
        print("\nEntrando na partida...")
        payload = {"jogadorId": self.player_id}
        response = requests.post(f"{BASE_URL}/jogos/{game_id}/entrar", json=payload)
        data = response.json()
        
        if data.get("sucesso"):
            self.game_id = game_id
            self.is_owner = False
            print("Você entrou na partida com sucesso!")
            time.sleep(2)
            self.game_loop()
        else:
            print(f"Erro ao entrar no jogo: {data.get('erro', {}).get('mensagem')}")
            time.sleep(2)

    def game_loop(self):
        """Main polling loop to update game state and prompt for actions."""
        while True:
            try:
                # Fetch state passing jogadorId as query param to get the specific hand
                response = requests.get(f"{BASE_URL}/jogos/{self.game_id}/estado?jogadorId={self.player_id}")
                data = response.json()
                
                if not data.get("sucesso"):
                    print(f"Erro ao obter estado: {data.get('erro', {}).get('mensagem')}")
                    time.sleep(3)
                    break
                
                state = data["dados"]
                self.render_game_state(state)
                
                if state.get("status") == "FINALIZADO":
                    print("\nA partida acabou!")
                    input("Pressione ENTER para voltar ao menu...")
                    break
                
                if state.get("status") == "AGUARDANDO_JOGADORES":
                    if self.is_owner:
                        print("\n[Dono da Sala] Aguardando oponentes...")
                        action = input("Digite 'I' e pressione ENTER para INICIAR, ou apenas ENTER para atualizar a lista: ").strip().upper()
                        if action == "I":
                            self.start_game()
                        continue 
                    else:
                        print("\nAguardando o dono da sala iniciar a partida...")
                        time.sleep(2)
                        continue
                    
                # If it's my turn, wait for input
                if state.get("jogadorDaVez") == self.player_id and state.get("status") == "EM_ANDAMENTO":
                    self.handle_my_turn(state)
                else:
                    # If it's not my turn, sleep and poll again
                    time.sleep(2)
                    
            except requests.exceptions.ConnectionError:
                print("\nConexão com o servidor perdida. Tentando novamente...")
                time.sleep(3)
    
    def start_game(self):
        """Dispara o início da partida no servidor."""
        if not self.game_id:
            print("\nVocê precisa estar em um jogo para iniciá-lo.")
            time.sleep(2)
            return

        print(f"\nIniciando partida {self.game_id}...")
        try:
            response = requests.post(f"{BASE_URL}/jogos/{self.game_id}/iniciar", json={"jogadorId": self.player_id})
            data = response.json()
            
            if data.get("sucesso"):
                print("Partida iniciada com sucesso! O jogo começou.")
            else:
                print(f"Erro ao iniciar: {data.get('erro', {}).get('mensagem')}")
        except requests.exceptions.RequestException as e:
            print(f"Erro de conexão ao iniciar partida: {e}")
            
        time.sleep(2)

    def render_game_state(self, state: dict):
        """Prints the table, top card, other players, and my hand."""
        self.clear_screen()
        print(f"--- PARTIDA: {self.game_id} | STATUS: {state.get('status')} ---")
        print(f"Sentido: {state.get('sentido', 'HORARIO')} | Cor Atual: {state.get('corAtual', 'N/A')}")
        print("-" * 50)
        
        # Print Opponents
        print("JOGADORES:")
        for p in state.get("jogadores", []):
            indicador_vez = " <--- (Vez dele)" if p['jogadorId'] == state.get("jogadorDaVez") else ""
            indicador_eu = " (Você)" if p['jogadorId'] == self.player_id else ""
            uno_status = " [GRITOU UNO!]" if p.get('chamouUno') else ""
            print(f"  {p['nome']}{indicador_eu}: {p['quantidadeCartas']} cartas {uno_status}{indicador_vez}")
            
        print("-" * 50)
        
        # Print Top Card
        top_card = state.get("cartaTopo")
        if top_card:
            val = top_card.get('valor')
            val_str = f" {val}" if val else ""
            print(f"CARTA DO TOPO: [{top_card.get('cor')} - {top_card.get('tipo')}{val_str}]")
        else:
            print("CARTA DO TOPO: [ Nenhuma carta na mesa ainda ]")
            
        print("-" * 50)
        
        # Print My Hand
        print("SUA MÃO:")
        minha_mao = state.get("minhaMao", [])
        if not minha_mao:
            print("  Nenhuma carta.")
        else:
            for idx, carta in enumerate(minha_mao):
                val = carta.get('valor')
                val_str = f" {val}" if val else ""
                print(f"  [{idx}] {carta.get('cor')} - {carta.get('tipo')}{val_str}")
        print("=" * 50)

    def handle_my_turn(self, state: dict):
        """Prompts the user for an action when it is their turn."""
        print("\nÉ A SUA VEZ!")
        print("Ações disponíveis:")
        print("  [0 a N] -> Digite o número da carta para jogar")
        print("  [C] -> Comprar carta")
        print("  [U] -> Gritar UNO")
        
        action = input("\nO que deseja fazer? ").strip().upper()
        
        if action == 'C':
            # Note: You will need to implement this endpoint in your FastAPI backend
            requests.post(f"{BASE_URL}/jogos/{self.game_id}/comprar", json={"jogadorId": self.player_id})
        
        elif action == 'U':
            # Note: You will need to implement this endpoint in your FastAPI backend
            requests.post(f"{BASE_URL}/jogos/{self.game_id}/uno", json={"jogadorId": self.player_id})
            
        elif action.isdigit():
            idx = int(action)
            minha_mao = state.get("minhaMao", [])
            
            if 0 <= idx < len(minha_mao):
                carta = minha_mao[idx]
                payload = {
                    "jogadorId": self.player_id,
                    "cartaId": carta["id"]
                }
                
                # If it's a wildcard, ask for the new color
                if carta["tipo"] in ["CORINGA", "MAIS_QUATRO"]:
                    cor = input("Escolha a nova cor (AMARELO, AZUL, VERMELHO, VERDE): ").strip().upper()
                    payload["corEscolhida"] = cor
                
                response = requests.post(f"{BASE_URL}/jogos/{self.game_id}/jogarCarta", json=payload)
                data = response.json()
                
                if not data.get("sucesso"):
                    print(f"\nJogada Inválida: {data.get('erro', {}).get('mensagem')}")
                    time.sleep(2)
            else:
                print("Índice de carta inválido.")
                time.sleep(1)

    def show_leaderboard(self):
        """Fetches and displays the top 10 winners."""
        self.clear_screen()
        print("="*40)
        print(f"{'LEADERBOARD - TOP 10 VENCEDORES':^40}")
        print("="*40)
        
        try:
            response = requests.get(f"{BASE_URL}/leaderboard")
            data = response.json()
            
            if data.get("sucesso"):
                jogadores = data.get("dados", [])
                if not jogadores:
                    print(f"{'Nenhum vencedor registrado ainda.':^40}")
                else:
                    # Cabeçalho da tabela
                    print(f"{'NOME':<25} | {'VITÓRIAS':>10}")
                    print("-" * 40)
                    for p in jogadores:
                        print(f"{p['nome']:<25} | {p['vitorias']:>10}")
            else:
                print("Erro ao carregar leaderboard.")
        except Exception as e:
            print(f"Erro de conexão: {e}")
            
        print("="*40)
        input("\nPressione ENTER para voltar ao menu...")

if __name__ == "__main__":
    client = UnoClient()
    try:
        client.authenticate()
        client.main_menu()
    except KeyboardInterrupt:
        print("\nSaindo do jogo...")
        sys.exit(0)