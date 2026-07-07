import os
import pyodbc
import requests
import time
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

def formata_moeda(valor):
    try:
        if valor is None: return "R$ 0,00"
        # Converte para R$ 1.500,00
        s = f"{float(valor):,.2f}"
        s = s.replace(',', 'v').replace('.', ',').replace('v', '.')
        return f"R$ {s}"
    except:
        return "R$ 0,00"

# ==========================================
# 1. CONFIGURAÇÕES DO BANCO DE DADOS (SQL SERVER)
# ==========================================
# Substitua com os dados reais do seu servidor
SERVER = os.getenv('DB_SERVER')
DATABASE = os.getenv('DB_DATABASE')
USERNAME = os.getenv('DB_USERNAME')
PASSWORD = os.getenv('DB_PASSWORD')

# String de conexão usando ODBC Driver (o padrão na maioria dos Windows)
# Se der erro de driver, você pode trocar por 'SQL Server'
conn_str = f'DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={SERVER};DATABASE={DATABASE};UID={USERNAME};PWD={PASSWORD}'

# ==========================================
# 2. CONFIGURAÇÕES DO WAHA
# ==========================================
WAHA_URL = f"{os.getenv('WAHA_URL', 'http://localhost:3000')}/api/sendText"
WAHA_API_KEY = os.getenv('WAHA_API_KEY')
WAHA_SESSION = "default"

# ==========================================
# 3. LÓGICA DE DISPARO
# ==========================================
def disparar_mensagens():
    print("[*] Conectando ao SQL Server...")
    try:
        conn = pyodbc.connect(conn_str)
        cursor = conn.cursor()
        print("[✔] Banco de Dados Conectado!\n")
        
        # -------------------------------------------------------------
        # IMPORTANTE: Altere os nomes das colunas e da tabela aqui!
        # Assumimos que existe uma coluna 'status' que indica se já foi enviado.
        # -------------------------------------------------------------
        query = "SELECT nome, telefone, setor FROM ia_wpp_telefones WHERE ativo = 1"
        cursor.execute(query)
        
        registros = cursor.fetchall()
        
        if not registros:
            print("[-] Nenhuma mensagem pendente no banco para enviar.")
            return

        print(f"[*] Foram encontrados {len(registros)} clientes para envio. Iniciando disparos...\n")

        for row in registros:
            # Pegando as informações da linha principal
            nome = row[0].strip() if row[0] else ""
            telefone_bruto = str(row[1]).strip()
            setor_usuario = str(row[2]).strip() if len(row) > 2 and row[2] else ""
            
            # Tratamento rápido do telefone
            telefone = telefone_bruto.replace(" ", "").replace("-", "").replace("+", "")
            if not telefone.startswith("55"):
                telefone = f"55{telefone}"
                
            # Formata a mensagem principal de bom dia
            mensagem_bom_dia = f"Olá {nome}!\n\nBom dia, sou o 'Assistente Virtual Genérico', estou aqui para ajudar você com o que precisar, seguem alguns dados para ajudar no seu dia."

            # Prepara o pacote do bom dia para o WAHA
            waha_headers = {
                "X-Api-Key": WAHA_API_KEY,
                "Content-Type": "application/json"
            }
            waha_payload_bom_dia = {
                "session": WAHA_SESSION,
                "chatId": f"{telefone}@c.us",
                "text": mensagem_bom_dia
            }

            print(f"-> Enviando Bom Dia para {nome} ({telefone})... ", end="")
            
            # Dispara a primeira mensagem (Bom Dia)
            try:
                wa_resp = requests.post(WAHA_URL, headers=waha_headers, json=waha_payload_bom_dia, timeout=10)
                if wa_resp.status_code in (200, 201):
                    print("[OK]")
                    # Força uma pequena pausa para garantir que o WhatsApp entregue o bom dia ANTES da lista
                    time.sleep(1.5)
                else:
                    print(f"[ERRO DO WAHA] Código {wa_resp.status_code}: {wa_resp.text}")
            except Exception as e:
                print(f"[FALHA NA REDE] {e}")
                
            # ================================================
            # SEGUNDA MENSAGEM: CONSULTA DE VISITAS (SQL HANA)
            # ================================================
            if setor_usuario:
                # Pega a data de hoje formatada (AAAA-MM-DD para o SQL Server)
                hoje_sql = datetime.now().strftime('%Y-%m-%d')
                
                query_visitas = """
                    SELECT id_cliente, nome_cliente, data_visita 
                    FROM tabela_visitas 
                    INNER JOIN tabela_clientes ON id_cliente = id_cliente_visita
                    WHERE cast(data_visita as date) = ? 
                      AND id_representante = (
                          SELECT id_representante FROM tabela_vendedores WHERE setor = ? AND ativo = 1
                      )
                    ORDER BY data_visita ASC
                """
                cursor.execute(query_visitas, (hoje_sql, setor_usuario))
                visitas = cursor.fetchall()
                
                if visitas:
                    # Monta a listagem em texto
                    lista_texto = "*Suas visitas agendadas para hoje:*\n\n"
                    for vis in visitas:
                        codigo = vis[0]
                        cliente = vis[1].strip() if vis[1] else "Sem Nome"
                        # Se DTVISITA for um objeto datetime, podemos pegar só a hora. Se for string, tentamos exibir limpo.
                        hora_visita = vis[2].strftime('%H:%M') if hasattr(vis[2], 'strftime') else str(vis[2])
                        
                        lista_texto += f"🔹 {codigo} - {cliente} (⏰ {hora_visita})\n"
                        
                    # Prepara pacote da segunda mensagem
                    waha_payload_visitas = {
                        "session": WAHA_SESSION,
                        "chatId": f"{telefone}@c.us",
                        "text": lista_texto
                    }
                    
                    print(f"   -> Enviando lista de visitas para {nome}... ", end="")
                    try:
                        wa_resp_visitas = requests.post(WAHA_URL, headers=waha_headers, json=waha_payload_visitas, timeout=10)
                        if wa_resp_visitas.status_code in (200, 201):
                            print("[OK]")
                        else:
                            print(f"[ERRO DO WAHA] {wa_resp_visitas.text}")
                    except Exception as e:
                        print(f"[FALHA NA REDE] {e}")
                else:
                    print(f"   -> Sem visitas hoje para {nome}.")

            # ================================================
            # TERCEIRA MENSAGEM: FATURAMENTO E OBJETIVOS
            # ================================================
            if setor_usuario:
                hoje = datetime.now()
                ano_atual = hoje.year
                mes_atual = hoje.month
                
                # Descobre o trimestre (1 a 4) e a posição do mês dentro dele (1, 2 ou 3)
                trimestre_atual = (mes_atual - 1) // 3 + 1
                posicao_trimestre = (mes_atual - 1) % 3 + 1
                
                # Define a tabela baseada na regra do trimestre
                if posicao_trimestre == 1:
                    tabela_fornecedores = "tabela_metas_trimestre_1"
                elif posicao_trimestre == 2:
                    tabela_fornecedores = "tabela_metas_trimestre_2"
                else:
                    tabela_fornecedores = "tabela_metas_trimestre_3"

                query_faturamento = f"""
                    select setor, sum(faturado) fat, sum(objetivo) obj from tabela_metas_remuneracao where mes = ? and ano = ? and setor = ? group by setor
                    union all 
                    select setor, sum(faturado) fat, sum(objetivo) obj from tabela_metas_representante where mes = ? and ano = ? and setor = ? group by setor
                    union all
                    select setor, sum(faturado) fat, sum(objetivo) obj from {tabela_fornecedores} where ano = ? and trimestre = ? and setor = ? group by setor
                """
                
                # Passamos os argumentos na ordem exata dos "?" da query (9 interrogações)
                parametros_fat = (
                    mes_atual, ano_atual, setor_usuario,
                    mes_atual, ano_atual, setor_usuario,
                    ano_atual, trimestre_atual, setor_usuario
                )
                
                cursor.execute(query_faturamento, parametros_fat)
                resultado_faturamento = cursor.fetchall()
                
                if resultado_faturamento:
                    # Como o vendedor só participa de 1 concurso, só deve vir 1 linha
                    linha_fat = resultado_faturamento[0]
                    v_fat = linha_fat[1]
                    v_obj = linha_fat[2]
                    
                    texto_faturamento = (
                        "🏆 *Seu Acompanhamento de Metas*\n\n"
                        f"💰 *Faturado:* {formata_moeda(v_fat)}\n"
                        f"🎯 *Objetivo:* {formata_moeda(v_obj)}"
                    )
                    
                    # Prepara pacote da terceira mensagem
                    waha_payload_fat = {
                        "session": WAHA_SESSION,
                        "chatId": f"{telefone}@c.us",
                        "text": texto_faturamento
                    }
                    
                    # Pausa para o WhatsApp mandar na ordem
                    time.sleep(1.5)
                    print(f"   -> Enviando faturamento para {nome}... ", end="")
                    try:
                        wa_resp_fat = requests.post(WAHA_URL, headers=waha_headers, json=waha_payload_fat, timeout=10)
                        if wa_resp_fat.status_code in (200, 201):
                            print("[OK]")
                        else:
                            print(f"[ERRO DO WAHA] {wa_resp_fat.text}")
                    except Exception as e:
                        print(f"[FALHA NA REDE] {e}")

            # ================================================
            # QUARTA MENSAGEM: POSITIVAÇÃO DE CLIENTES (90 DIAS)
            # ================================================
            if setor_usuario:
                query_positivacao = """
                    select count(distinct id_cliente) positivados, dbo.FN_QTD_CLIENTES(id_vendedor) QtCliente 
                    from tabela_vendas 
                    where data_venda >= getdate() - 90 and setor = ? group by id_vendedor
                """
                
                cursor.execute(query_positivacao, (setor_usuario,))
                resultado_positivacao = cursor.fetchall()
                
                if resultado_positivacao:
                    linha_pos = resultado_positivacao[0]
                    clientes_positivados = linha_pos[0] if linha_pos[0] else 0
                    clientes_carteira = linha_pos[1] if linha_pos[1] else 0
                    
                    texto_positivacao = (
                        f"📊 *Positivação da Carteira*\n\n"
                        f"Nos últimos 90 dias você positivou *{clientes_positivados} clientes* "
                        f"dos *{clientes_carteira} clientes* da sua carteira."
                    )
                    
                    waha_payload_pos = {
                        "session": WAHA_SESSION,
                        "chatId": f"{telefone}@c.us",
                        "text": texto_positivacao
                    }
                    
                    # Pausa para o WhatsApp mandar na ordem
                    time.sleep(1.5)
                    print(f"   -> Enviando positivação para {nome}... ", end="")
                    try:
                        wa_resp_pos = requests.post(WAHA_URL, headers=waha_headers, json=waha_payload_pos, timeout=10)
                        if wa_resp_pos.status_code in (200, 201):
                            print("[OK]")
                        else:
                            print(f"[ERRO DO WAHA] {wa_resp_pos.text}")
                    except Exception as e:
                        print(f"[FALHA NA REDE] {e}")

            # ================================================
            # PAUSA ANTI-BANIMENTO DO WHATSAPP
            # ================================================
            # Nunca mande 100 mensagens por segundo ou seu chip será banido em 2 minutos.
            time.sleep(3) # Pausa de 3 segundos entre cada cliente
            
        print("\n[✔] Lote de disparos finalizado com sucesso!")
        
    except Exception as erro_banco:
        print(f"[!] Erro no Banco de Dados: {erro_banco}")
        
    finally:
        # Fecha a conexão
        if 'conn' in locals():
            conn.close()

if __name__ == "__main__":
    disparar_mensagens()
