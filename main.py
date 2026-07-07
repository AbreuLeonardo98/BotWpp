import os
import httpx
import pyodbc
import uvicorn
import time
from datetime import datetime
from fastapi import FastAPI, Request, HTTPException, BackgroundTasks
from dotenv import load_dotenv

load_dotenv()

# ==========================================
# CONFIGURAÇÕES E CONSTANTES (WAHA)
# ==========================================

ENDPOINT_IA = os.getenv('ENDPOINT_IA', "http://localhost:7000/wpp")  # Troque 5000 pela porta real do seu programa

app = FastAPI(title="Middleware WAHA -> IA", version="1.0.0")

# ==========================================
# MEMÓRIA (CÉREBRO DO MENU)
# ==========================================
user_states = {}

def get_user_state(telefone):
    now = time.time()
    state = user_states.get(telefone)
    if state:
        # 20 minutos de inatividade (1200 segundos) reseta para o MENU
        if now - state['last_time'] > 1200:
            state['mode'] = 'MENU'
        state['last_time'] = now
    else:
        state = {'mode': 'MENU', 'last_time': now}
        user_states[telefone] = state
    return state

# Função de atalho para o robô mandar mensagens sem acionar a IA
async def enviar_mensagem_menu(telefone_original: str, texto: str):
    waha_url = f"{os.getenv('WAHA_URL')}/api/sendText"
    waha_headers = {
        "X-Api-Key": os.getenv('WAHA_API_KEY'),
        "Content-Type": "application/json"
    }
    waha_payload = {
        "session": "default",
        "chatId": telefone_original,
        "text": texto
    }
    async with httpx.AsyncClient() as waha_client:
        try:
            await waha_client.post(waha_url, headers=waha_headers, json=waha_payload, timeout=10.0)
        except Exception:
            pass

def is_user_authorized(telefone_limpo: str) -> bool:
    """Verifica rapidamente se o número existe na tabela de telefones antes de prosseguir."""
    SERVER = os.getenv('DB_SERVER')
    DATABASE = os.getenv('DB_DATABASE')
    USERNAME = os.getenv('DB_USERNAME')
    PASSWORD = os.getenv('DB_PASSWORD')
    conn_str = f'DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={SERVER};DATABASE={DATABASE};UID={USERNAME};PWD={PASSWORD}'
    try:
        conn = pyodbc.connect(conn_str)
        cursor = conn.cursor()
        telefone_sem_55 = telefone_limpo[2:] if telefone_limpo.startswith('55') else telefone_limpo
        query = """
            SELECT top 1 1 FROM ia_wpp_telefones 
            WHERE REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(telefone, '(', ''), ')', ''), '-', ''), ' ', ''), '+', '') LIKE '%' + ?
            OR ID = ?
        """
        cursor.execute(query, (telefone_sem_55, telefone_limpo))
        row = cursor.fetchone()
        conn.close()
        return bool(row)
    except Exception as e:
        print(f"[!] Erro ao checar autorização de segurança: {e}")
        return False

# ==========================================
# BANCO DE DADOS E CONSULTA DE PRODUTOS
# ==========================================
def formata_moeda(valor):
    try:
        if valor is None: return "R$ 0,00"
        s = f"{float(valor):,.2f}"
        s = s.replace(',', 'v').replace('.', ',').replace('v', '.')
        return f"R$ {s}"
    except:
        return "R$ 0,00"

async def consultar_produto_banco(telefone_original: str, termo: str):
    await enviar_mensagem_menu(telefone_original, "Pode deixar, vou procurar os dados aqui e já te trago, pode ser que demore um pouquinho 🔍")
    
    SERVER = os.getenv('DB_SERVER')
    DATABASE = os.getenv('DB_DATABASE')
    USERNAME = os.getenv('DB_USERNAME')
    PASSWORD = os.getenv('DB_PASSWORD')
    conn_str = f'DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={SERVER};DATABASE={DATABASE};UID={USERNAME};PWD={PASSWORD}'
    
    try:
        conn = pyodbc.connect(conn_str)
        cursor = conn.cursor()
        
        termo_lower = termo.lower()
        if "desconto" in termo_lower or "promo" in termo_lower:
            # Comando especial para ver todos os descontos
            query = """
                select  v.id_produto, m.nome_produto, preco_padrao, preco_canal_1, preco_canal_2, preco_canal_3, desconto_perc, codigo_barras 
                from tabela_precos v
                inner join tabela_produtos m on m.id_produto = v.id_produto
                where desconto_perc > 0
                order by desconto_perc desc
            """
            cursor.execute(query)
            resultados = cursor.fetchall()
            if not resultados:
                await enviar_mensagem_menu(telefone_original, "Nenhum produto em promoção no momento.\n_(Digite outro produto ou sair)_")
                return
            resposta = f"🔥 *Produtos em Promoção (Top 30):*\n"
        else:
            # Busca normal por nome/codigo
            termo_like = f"%{termo}%"
            query = """
                select top 10 v.id_produto, m.nome_produto, preco_padrao, preco_canal_1, preco_canal_2, preco_canal_3, desconto_perc, codigo_barras 
                from tabela_precos v
                inner join tabela_produtos m on m.id_produto = v.id_produto
                where v.id_produto = ? or m.nome_produto like ? or codigo_barras = ?
            """
            cursor.execute(query, (termo, termo_like, termo))
            resultados = cursor.fetchall()
            
            if not resultados:
                await enviar_mensagem_menu(telefone_original, f"Nenhum produto encontrado para '{termo}'.\n\nDigite outro nome ou código para pesquisar, ou digite *sair* para voltar ao menu.")
                return
            resposta = f"🛒 *Resultados para '{termo}':*\n"
        
        for row in resultados:
            cod = row[0]
            nome = row[1]
            p28 = float(row[2]) if row[2] else 0.0
            pfarma = float(row[3]) if row[3] else 0.0
            palim = float(row[4]) if row[4] else 0.0
            pperf = float(row[5]) if row[5] else 0.0
            u_brief = float(row[6]) if row[6] else 0.0
            
            resposta += f"\n🔹 *{cod} - {nome}*\n"
            
            # Checagem de Promoção
            if u_brief > 0:
                preco_promo = p28 - (p28 * (u_brief / 100))
                resposta += f"🔥 *PROMOÇÃO:* {formata_moeda(preco_promo)} (Desc: {u_brief}%)\n"
                
            # Verifica se os canais são idênticos
            if p28 == pfarma == palim == pperf:
                resposta += f"💰 Preço Único: {formata_moeda(p28)}\n"
            else:
                resposta += f"💰 28 Dias: {formata_moeda(p28)}\n"
                resposta += f"💊 Farma: {formata_moeda(pfarma)}\n"
                resposta += f"🥫 Alimentar: {formata_moeda(palim)}\n"
                resposta += f"🧴 Perfumaria: {formata_moeda(pperf)}\n"
                
        resposta += "\n_(Pode digitar outro produto para consultar ou *sair* para voltar ao menu)_"
        await enviar_mensagem_menu(telefone_original, resposta)
        
    except Exception as e:
        await enviar_mensagem_menu(telefone_original, f"⚠️ Erro ao consultar o banco: {e}")
    finally:
        if 'conn' in locals():
            conn.close()

async def consultar_pedidos_banco(telefone_original: str, telefone_limpo: str, termo: str):
    await enviar_mensagem_menu(telefone_original, "Pode deixar, vou procurar os dados aqui e já te trago 🔍")
    
    SERVER = os.getenv('DB_SERVER')
    DATABASE = os.getenv('DB_DATABASE')
    USERNAME = os.getenv('DB_USERNAME')
    PASSWORD = os.getenv('DB_PASSWORD')
    conn_str = f'DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={SERVER};DATABASE={DATABASE};UID={USERNAME};PWD={PASSWORD}'
    
    try:
        conn = pyodbc.connect(conn_str)
        cursor = conn.cursor()
        
        # 1. Descobrir o Setor do Usuário (Busca por Telefone Limpo ou pelo novo campo ID/LID)
        telefone_sem_55 = telefone_limpo[2:] if telefone_limpo.startswith('55') else telefone_limpo
        query_setor = """
            SELECT top 1 setor FROM ia_wpp_telefones 
            WHERE REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(telefone, '(', ''), ')', ''), '-', ''), ' ', ''), '+', '') LIKE '%' + ?
            OR ID = ?
        """
        cursor.execute(query_setor, (telefone_sem_55, telefone_limpo))
        row_setor = cursor.fetchone()
        
        if not row_setor:
            await enviar_mensagem_menu(telefone_original, f"Desculpe, seu número de telefone não está cadastrado em nenhum setor para consulta de pedidos.\n\n_(Debug do Robô: Procurando pela base {telefone_sem_55} ou ID {telefone_limpo})_")
            return
            
        setor = str(row_setor[0])
        termo_lower = termo.strip().lower()
        
        # 2. Lógica "Todos" vs "Código do Cliente"
        if termo_lower == "todos":
            filtro_cliente = ""
            params = [setor, setor, setor, setor]
        else:
            filtro_cliente = " and c.id_cliente = ? "
            params = [setor, termo, setor, termo, setor, termo, setor, termo]
            
        query = f"""
            select top 6 id_cliente, num_pedido, status, valor_total, convert(varchar, data_pedido, 103) as DataBR from
            (
                select r.data_pedido, c.id_cliente, num_pedido, 'ABERTO' Status, valor_total from tabela_pedidos_abertos r
                inner join tabela_itens_abertos r1 on r.id_pedido = r1.id_pedido
                inner join tabela_clientes c on c.id_cliente = r.id_cliente
                where status_pedido = 'O' and r.id_vendedor = (select top 1 id_vendedor from tabela_vendedores where ativo = 1 and setor = ?)
                and data_pedido >= DATEADD(year, -1, getdate()) {filtro_cliente}

                union all 

                select r.data_pedido, c.id_cliente, num_pedido, 'FATURADO' Status, sum(quantidade * preco) valor_total from tabela_vendas r
                inner join tabela_itens_venda r1 on r.id_pedido = r1.id_pedido
                inner join tabela_clientes c on c.id_cliente = r.id_cliente
                where status_cancelado = 'N' and r.id_vendedor = (select top 1 id_vendedor from tabela_vendedores where ativo = 1 and setor = ?)
                and data_pedido >= DATEADD(year, -1, getdate()) {filtro_cliente}
                group by c.id_cliente, num_pedido, r.data_pedido

                union all 

                select r.data_pedido, c.id_cliente, num_pedido, 'CANCELADO' Status, sum(quantidade * preco) valor_total from tabela_vendas r
                inner join tabela_itens_venda r1 on r.id_pedido = r1.id_pedido
                inner join tabela_clientes c on c.id_cliente = r.id_cliente
                where status_cancelado = 'Y' and r.id_vendedor = (select top 1 id_vendedor from tabela_vendedores where ativo = 1 and setor = ?)
                and data_pedido >= DATEADD(year, -1, getdate()) {filtro_cliente}
                group by r.data_pedido, c.id_cliente, num_pedido

                union all 

                select r.data_inclusao data_pedido, c.id_cliente, r.num_pedido_processando num_pedido, 'EM PROCESSAMENTO' Status, sum(qtd_pedida * valor_unitario) valor_total from tabela_pedidos_processando r
                inner join tabela_itens_processando r1 on r.num_pedido_processando = r1.num_pedido_processando
                inner join tabela_clientes c on c.id_cliente = r.id_cliente
                and cast(data_inclusao as date) = cast(getdate() as date)
                where r.processado = 'N' and r.usuario_inclusao = ? {filtro_cliente}
                group by r.num_pedido_processando, c.id_cliente, r.data_inclusao 
            ) x
            order by data_pedido desc
        """
        
        cursor.execute(query, tuple(params))
        resultados = cursor.fetchall()
        
        if not resultados:
            await enviar_mensagem_menu(telefone_original, "Nenhum pedido recente encontrado.\n_(Digite outro cliente, Todos, ou sair)_")
            return
            
        resposta = f"📦 *Últimos Pedidos:*\n"
        
        # Cria um cache no estado do usuário para salvar os números dos pedidos listados
        if telefone_limpo not in user_states:
            user_states[telefone_limpo] = {'mode': 'CONSULTA_PEDIDO', 'last_interaction': time.time()}
        user_states[telefone_limpo]['pedidos_cache'] = {}
        
        for idx, row in enumerate(resultados, 1):
            c_code = row[0]
            n_ped = row[1]
            status = row[2]
            valor = row[3]
            dt_br = row[4]
            
            # Salva o número real do pedido e o status associados à opção (1, 2, 3...)
            user_states[telefone_limpo]['pedidos_cache'][str(idx)] = {"n_ped": n_ped, "status": status}
            
            resposta += f"\n*{idx}* - 🗓️ *{dt_br}* | Cliente: {c_code}\n"
            resposta += f"🔸 Pedido: {n_ped}\n"
            resposta += f"📌 Status: {status}\n"
            resposta += f"💰 Valor: {formata_moeda(valor)}\n"
            
        resposta += "\n_(Para ver os itens de um pedido, digite o número *1*, *2*, *3*... ou pesquise outro cliente/Todos)_"
        await enviar_mensagem_menu(telefone_original, resposta)
        
    except Exception as e:
        await enviar_mensagem_menu(telefone_original, f"⚠️ Erro ao consultar o banco de pedidos: {e}")
    finally:
        if 'conn' in locals():
            conn.close()

async def consultar_itens_pedido_banco(telefone_original: str, n_ped: str, status: str):
    await enviar_mensagem_menu(telefone_original, "Pode deixar, vou procurar os dados aqui e já te trago 🔍")
    
    SERVER = os.getenv('DB_SERVER')
    DATABASE = os.getenv('DB_DATABASE')
    USERNAME = os.getenv('DB_USERNAME')
    PASSWORD = os.getenv('DB_PASSWORD')
    conn_str = f'DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={SERVER};DATABASE={DATABASE};UID={USERNAME};PWD={PASSWORD}'
    
    try:
        conn = pyodbc.connect(conn_str)
        cursor = conn.cursor()
        
        if status == 'ABERTO':
            query = """
                select r1.id_produto, r1.descricao, r1.quantidade, r1.preco, r1.quantidade * r1.preco 
                from tabela_pedidos_abertos r
                inner join tabela_itens_abertos r1 on r.id_pedido = r1.id_pedido
                where num_pedido = ?
            """
        elif status in ('FATURADO', 'CANCELADO'):
            query = """
                select r1.id_produto, r1.descricao, r1.quantidade, r1.preco, r1.quantidade * r1.preco 
                from tabela_vendas r
                inner join tabela_itens_venda r1 on r.id_pedido = r1.id_pedido
                where num_pedido = ?
            """
        elif status == 'EM PROCESSAMENTO':
            query = """
                select m.id_produto, m.nome_produto, r1.qtd_pedida, r1.valor_unitario, r1.qtd_pedida * r1.valor_unitario 
                from tabela_pedidos_processando r
                inner join tabela_itens_processando r1 on r.num_pedido_processando = r1.num_pedido_processando
                inner join tabela_produtos m on m.id_produto = r1.id_produto
                where r.num_pedido_processando = ?
            """
        else:
            await enviar_mensagem_menu(telefone_original, f"Status '{status}' não reconhecido para busca de itens.")
            return

        cursor.execute(query, (n_ped,))
        resultados = cursor.fetchall()
        
        if not resultados:
            await enviar_mensagem_menu(telefone_original, f"Não encontrei os itens do pedido *{n_ped}*.\n\n_(Para voltar, digite sair)_")
            return
            
        resposta = f"🧾 *Itens do Pedido {n_ped}*\n📌 Status: {status}\n"
        total_pedido = 0.0
        
        for row in resultados:
            cod_item = row[0]
            nome_item = str(row[1]).strip()
            qtd = float(row[2]) if row[2] else 0.0
            preco = float(row[3]) if row[3] else 0.0
            subtotal = float(row[4]) if row[4] else 0.0
            total_pedido += subtotal
            
            resposta += f"\n🔹 *{cod_item} - {nome_item}*\n"
            resposta += f"📦 Qtd: {qtd:g} un | 💰 Unit: {formata_moeda(preco)}\n"
            resposta += f"💵 Subtotal: {formata_moeda(subtotal)}\n"
            
        resposta += f"\n==================\n"
        resposta += f"📊 *Total do Pedido: {formata_moeda(total_pedido)}*\n"
        resposta += f"\n_(Digite o número de outro pedido listado antes, digite um novo código de cliente, ou *sair* para o menu)_"
        
        await enviar_mensagem_menu(telefone_original, resposta)
        
    except Exception as e:
        await enviar_mensagem_menu(telefone_original, f"⚠️ Erro ao consultar itens do pedido: {e}")
    finally:
        if 'conn' in locals():
            conn.close()

async def consultar_meta_banco(telefone_original: str, telefone_limpo: str):
    await enviar_mensagem_menu(telefone_original, "Pode deixar, vou procurar os dados aqui e já te trago 🔍")
    
    SERVER = os.getenv('DB_SERVER')
    DATABASE = os.getenv('DB_DATABASE')
    USERNAME = os.getenv('DB_USERNAME')
    PASSWORD = os.getenv('DB_PASSWORD')
    conn_str = f'DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={SERVER};DATABASE={DATABASE};UID={USERNAME};PWD={PASSWORD}'
    
    try:
        conn = pyodbc.connect(conn_str)
        cursor = conn.cursor()
        
        # 1. Descobrir o Setor do Usuário
        telefone_sem_55 = telefone_limpo[2:] if telefone_limpo.startswith('55') else telefone_limpo
        query_setor = """
            SELECT top 1 setor FROM ia_wpp_telefones 
            WHERE REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(telefone, '(', ''), ')', ''), '-', ''), ' ', ''), '+', '') LIKE '%' + ?
            OR ID = ?
        """
        cursor.execute(query_setor, (telefone_sem_55, telefone_limpo))
        row_setor = cursor.fetchone()
        
        if not row_setor:
            await enviar_mensagem_menu(telefone_original, f"Desculpe, seu número não está cadastrado em nenhum setor para consultar metas.\n\n_(Debug do Robô: Procurando base {telefone_sem_55} ou ID {telefone_limpo})_")
            return
            
        setor_usuario = str(row_setor[0])
        
        # 2. Regras de Data
        hoje = datetime.now()
        ano_atual = hoje.year
        mes_atual = hoje.month
        
        trimestre_atual = (mes_atual - 1) // 3 + 1
        posicao_trimestre = (mes_atual - 1) % 3 + 1
        
        if posicao_trimestre == 1:
            tabela_fornecedores = "tabela_metas_trimestre_1"
        elif posicao_trimestre == 2:
            tabela_fornecedores = "tabela_metas_trimestre_2"
        else:
            tabela_fornecedores = "tabela_metas_trimestre_3"

        # 3. Executa a Query
        query_faturamento = f"""
            select fornecedor, setor, sum(faturado) fat, sum(objetivo) obj from tabela_metas_remuneracao where mes = ? and ano = ? and setor = ? group by fornecedor, setor
            union all 
            select fornecedor, setor, sum(faturado) fat, sum(objetivo) obj from tabela_metas_representante where mes = ? and ano = ? and setor = ? group by fornecedor, setor
            union all
            select fornecedor, setor, sum(faturado) fat, sum(objetivo) obj from {tabela_fornecedores} where ano = ? and trimestre = ? and setor = ? group by fornecedor, setor
        """
        
        parametros_fat = (
            mes_atual, ano_atual, setor_usuario,
            mes_atual, ano_atual, setor_usuario,
            ano_atual, trimestre_atual, setor_usuario
        )
        
        cursor.execute(query_faturamento, parametros_fat)
        resultado_faturamento = cursor.fetchall()
        
        if not resultado_faturamento:
            await enviar_mensagem_menu(telefone_original, "Você não possui metas cadastradas neste período.\n_(Digite sair para voltar ao menu)_")
            return
            
        resposta = "🏆 *Seu Acompanhamento de Metas por Fornecedor* (Lembre-se que o faturado é atualizado de madrugada)\n"
        for row in resultado_faturamento:
            fornec = str(row[0]).strip() if row[0] else "Geral"
            v_fat = row[2]
            v_obj = row[3]
            
            resposta += f"\n🏢 *{fornec}*\n"
            resposta += f"💰 Faturado: {formata_moeda(v_fat)}\n"
            resposta += f"🎯 Objetivo: {formata_moeda(v_obj)}\n"
            
        resposta += "\n_(Para voltar ao menu inicial, digite *sair*)_"
        await enviar_mensagem_menu(telefone_original, resposta)
        
    except Exception as e:
        await enviar_mensagem_menu(telefone_original, f"⚠️ Erro ao consultar metas: {e}")
    finally:
        if 'conn' in locals():
            conn.close()

def inserir_log_auditoria_ia(pergunta: str, comando_sql: str):
    SERVER = os.getenv('DB_SERVER')
    DATABASE = os.getenv('DB_DATABASE')
    USERNAME = os.getenv('DB_USERNAME')
    PASSWORD = os.getenv('DB_PASSWORD')
    conn_str = f'DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={SERVER};DATABASE={DATABASE};UID={USERNAME};PWD={PASSWORD}'
    
    try:
        conn = pyodbc.connect(conn_str)
        cursor = conn.cursor()
        query = "INSERT INTO LOG_AUDITORIA_IA (pergunta, comandoSQL) VALUES (?, ?)"
        cursor.execute(query, (pergunta, comando_sql))
        conn.commit()
    except Exception as e:
        print(f"[!] Erro ao inserir log de auditoria: {e}")
    finally:
        if 'conn' in locals():
            conn.close()

# ==========================================
# INTEGRAÇÃO COM A INTELIGÊNCIA ARTIFICIAL
# ==========================================
async def chamar_ia(telefone_original: str, telefone: str, pergunta: str, conversa_nova: bool = False, is_retry: bool = False):
    if not is_retry:
        await enviar_mensagem_menu(telefone_original, "Deixa comigo! Vou analisar sua solicitação e já te respondo 🤖🔍")
    
    SERVER = os.getenv('DB_SERVER')
    DATABASE = os.getenv('DB_DATABASE')
    USERNAME = os.getenv('DB_USERNAME')
    PASSWORD = os.getenv('DB_PASSWORD')
    conn_str = f'DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={SERVER};DATABASE={DATABASE};UID={USERNAME};PWD={PASSWORD}'
    
    setor = "Geral"
    try:
        conn = pyodbc.connect(conn_str)
        cursor = conn.cursor()
        
        telefone_sem_55 = telefone[2:] if telefone.startswith('55') else telefone
        query_setor = """
            SELECT top 1 setor FROM ia_wpp_telefones 
            WHERE REPLACE(REPLACE(REPLACE(REPLACE(REPLACE(telefone, '(', ''), ')', ''), '-', ''), ' ', ''), '+', '') LIKE '%' + ?
            OR ID = ?
        """
        cursor.execute(query_setor, (telefone_sem_55, telefone))
        row_setor = cursor.fetchone()
        
        if row_setor:
            setor = str(row_setor[0])
            
    except Exception as e:
        print(f"[!] Erro ao buscar setor na IA: {e}")
    finally:
        if 'conn' in locals():
            conn.close()
            
    estado = get_user_state(telefone)
    session_id = estado.get('session_id')
    ENDPOINT_SESSION = ENDPOINT_IA.replace("/wpp", "/session")
    
    if conversa_nova or not session_id:
        try:
            async with httpx.AsyncClient() as client:
                resp_session = await client.post(ENDPOINT_SESSION, json={}, timeout=10.0)
                if resp_session.status_code in (200, 201):
                    session_data = resp_session.json()
                    session_id = session_data.get("session_id")
                    estado['session_id'] = session_id
                else:
                    await enviar_mensagem_menu(telefone_original, "⚠️ Ocorreu um erro ao iniciar a sessão com a IA.")
                    return
        except Exception as e:
            await enviar_mensagem_menu(telefone_original, f"⚠️ Falha de comunicação ao iniciar a sessão: {e}")
            return
            
    payload = {
        "session_id": session_id,
        "question": pergunta,
        "setor": setor
    }
    
    try:
        async with httpx.AsyncClient() as client:
            # 1. Envia a pergunta para a IA
            print("[...] Aguardando IA pensar...", flush=True)
            texto_final = ""
            
            resp_ia = await client.post(ENDPOINT_IA, json=payload, timeout=120.0)
            
            comando_sql = ""
            if resp_ia.status_code in (200, 201):
                try:
                    dados_ia = resp_ia.json()
                    texto_final = dados_ia.get("answer", "")
                    erro_ia = dados_ia.get("error")
                    comando_sql = dados_ia.get("sql", "")  # Assumindo que a chave do comando SQL no JSON seja 'sql'
                    
                    if not texto_final and erro_ia:
                        texto_final = str(erro_ia)
                except Exception as ex:
                    texto_final = "⚠️ Erro ao decodificar a resposta da IA."
            elif resp_ia.status_code == 404 and "não encontrada ou expirada" in resp_ia.text:
                print("[!] Sessão expirada na IA. Renovando e tentando novamente...", flush=True)
                estado['session_id'] = None
                return await chamar_ia(telefone_original, telefone, pergunta, conversa_nova=True, is_retry=True)
            else:
                texto_final = f"⚠️ Erro na IA: {resp_ia.status_code} - {resp_ia.text}"
                            
            print(f"\n[<-] IA retornou a resposta! Texto final tem {len(texto_final)} caracteres.")
            
            # 2. Devolve a resposta pro WhatsApp (WAHA) usando uma nova conexão limpa
            if texto_final.strip():
                print(f"Buscando entregar no WAHA a resposta...")
                
                waha_url = f"{os.getenv('WAHA_URL')}/api/sendText"
                waha_headers = {
                    "X-Api-Key": os.getenv('WAHA_API_KEY'),
                    "Content-Type": "application/json"
                }
                waha_payload = {
                    "session": "default",
                    "chatId": telefone_original,  # USA O ID EXATO QUE CHEGOU
                    "text": texto_final
                }
                
                async with httpx.AsyncClient() as waha_client:
                    wa_resp = await waha_client.post(waha_url, headers=waha_headers, json=waha_payload, timeout=20.0)
                    if wa_resp.status_code in (200, 201):
                        print("[✔] Robô respondeu no celular do cliente!", flush=True)
                        
                        if comando_sql:
                            estado['mode'] = 'AVALIAR_RESPOSTA_IA'
                            estado['pergunta_pendente'] = pergunta
                            estado['sql_pendente'] = comando_sql
                            await enviar_mensagem_menu(telefone_original, "Essa resposta foi útil?\n\n*1* - Sim\n*2* - Não")
                    else:
                        print(f"[X] WAHA falhou ao enviar: {wa_resp.text}", flush=True)
            else:
                print("[!] A IA não devolveu nenhum texto aproveitável.", flush=True)
                msg_erro = "Desculpe, sou uma inteligência artificial que ainda está aprendendo. Poderia refazer sua pergunta de uma outra forma para que eu possa te ajudar? 🤔"
                await enviar_mensagem_menu(telefone_original, msg_erro)
                
    except Exception as e:
        print(f"[!] Falha crítica na comunicação: {e}", flush=True)

# ==========================================
# ROTAS DO SERVIDOR
# ==========================================

@app.post("/webhook/waha")
async def webhook_waha(request: Request, background_tasks: BackgroundTasks):
    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")
        
    event = data.get("event")
    
    # WAHA envia 'message' ou 'message.any'
    if event == "message":
        payload = data.get("payload", {})
        
        # Debug radical: Vamos ver tudo que o WAHA manda!
        print(f"\n[DEBUG PAYLOAD COMPLETO]: {data}", flush=True)
        
        if payload.get("fromMe", False):
            return {"status": "ignored"}
            
        telefone_completo = payload.get("from", "")
        telefone = telefone_completo.split("@")[0] if "@" in telefone_completo else telefone_completo
        
        texto_usuario = payload.get("body", "")
        
        if not texto_usuario.strip():
            return {"status": "ignored"}
            
        texto_limpo = texto_usuario.strip().lower()
        estado = get_user_state(telefone)
        
        # 0. Verificação de Segurança (Bloqueio de Invasores)
        if not estado.get('authorized', False):
            if is_user_authorized(telefone):
                estado['authorized'] = True
            else:
                print(f"[!] Bloqueio de Segurança: O número {telefone} tentou acessar o sistema.")
                
                msg_bloqueio = (
                    "🔒 *Acesso Restrito*\n\n"
                    "Olá! Infelizmente não identifiquei o seu número na nossa base de colaboradores autorizados.\n\n"
                    "👉 Por favor, *entre em contato com a equipe de TI* solicitando a liberação do seu acesso à nossa Assistente Virtual.\n\n"
                    f"_(Informe ao TI que o seu código de identificação atual é: *{telefone}*)_"
                )
                
                background_tasks.add_task(enviar_mensagem_menu, telefone_completo, msg_bloqueio)
                return {"status": "unauthorized"}
        
        # 1. Palavra-Chave Global de Fuga
        if texto_limpo == "sair":
            estado['mode'] = 'MENU'
            menu_texto = (
                "Você encerrou a tarefa atual. Voltamos ao Menu Principal!\n\n"
                "*1* - Consultar ultimos pedidos\n"
                "*2* - Consultar o valor de um produto\n"
                "*3* - Consultar minha meta\n"
                "*4* - Falar com a IA"
            )
            background_tasks.add_task(enviar_mensagem_menu, telefone_completo, menu_texto)
            return {"status": "processing"}
            
        # 2. Roteamento do Estado Atual
        if estado['mode'] == 'MENU':
            if texto_limpo == "1":
                estado['mode'] = 'CONSULTA_PEDIDO'
                background_tasks.add_task(enviar_mensagem_menu, telefone_completo, "Você entrou na *Consulta de Pedidos*.\n\nQual o Código do Cliente? (Ou digite a palavra *Todos* para ver o Top 6 geral).\n\n_(Para voltar, digite sair)_")
            elif texto_limpo == "2":
                estado['mode'] = 'CONSULTA_PRODUTO'
                background_tasks.add_task(enviar_mensagem_menu, telefone_completo, "Você entrou no modo *Consulta de Produto*.\n\nQual produto você quer consultar? (Digite o Nome, Código ou Cód. de Barras).\n\n_(Para voltar, digite sair)_")
            elif texto_limpo == "3":
                estado['mode'] = 'CONSULTA_META'
                background_tasks.add_task(consultar_meta_banco, telefone_completo, telefone)
            elif texto_limpo == "4":
                estado['mode'] = 'IA'
                estado['conversa_nova'] = True
                background_tasks.add_task(enviar_mensagem_menu, telefone_completo, "Você entrou no modo *Inteligência Artificial*.\n\nPode fazer sua pergunta ou pedir ajuda.\n\n_(Para voltar, digite sair)_")
            else:
                menu_texto = (
                    "Olá! Bem-vindo ao autoatendimento.\nComo posso te ajudar hoje?\n\n"
                    "*1* - Consultar status de um pedido\n"
                    "*2* - Consultar o valor de um produto\n"
                    "*3* - Consultar minha meta\n"
                    "*4* - Falar com a IA"
                )
                background_tasks.add_task(enviar_mensagem_menu, telefone_completo, menu_texto)
                
        elif estado['mode'] == 'CONSULTA_PEDIDO':
            print(f"\n[+] Consulta de Pedido solicitada por {telefone}: {texto_usuario}", flush=True)
            
            # Verifica se o que ele digitou foi uma das opções de pedidos anteriores (1, 2, 3...)
            cache_pedidos = estado.get('pedidos_cache', {})
            if texto_limpo in cache_pedidos:
                pedido_info = cache_pedidos[texto_limpo]
                n_ped = pedido_info['n_ped']
                status = pedido_info['status']
                background_tasks.add_task(consultar_itens_pedido_banco, telefone_completo, n_ped, status)
            else:
                background_tasks.add_task(consultar_pedidos_banco, telefone_completo, telefone, texto_usuario)
            
        elif estado['mode'] == 'CONSULTA_PRODUTO':
            print(f"\n[+] Consulta de Produto solicitada por {telefone}: {texto_usuario}", flush=True)
            background_tasks.add_task(consultar_produto_banco, telefone_completo, texto_usuario)
            
        elif estado['mode'] == 'CONSULTA_META':
            print(f"\n[+] Consulta de Meta solicitada por {telefone} no meio do fluxo, resetando para Menu.", flush=True)
            # Como a meta só tem 1 resultado e não tem submenu, se ele mandar msg aqui só manda de volta pro menu
            pass
            
        elif estado['mode'] == 'AVALIAR_RESPOSTA_IA':
            print(f"\n[+] Avaliação da IA por {telefone}: {texto_usuario}", flush=True)
            if texto_limpo == '1':
                pergunta_pendente = estado.get('pergunta_pendente', '')
                sql_pendente = estado.get('sql_pendente', '')
                if pergunta_pendente and sql_pendente:
                    background_tasks.add_task(inserir_log_auditoria_ia, pergunta_pendente, sql_pendente)
                background_tasks.add_task(enviar_mensagem_menu, telefone_completo, "Obrigado pelo feedback! Registrado com sucesso. ✅\n\n_(Pode continuar fazendo perguntas ou digite sair para voltar ao menu)_")
                estado['mode'] = 'IA'
                estado['pergunta_pendente'] = None
                estado['sql_pendente'] = None
            elif texto_limpo == '2':
                background_tasks.add_task(enviar_mensagem_menu, telefone_completo, "Obrigado pelo feedback! \n\n_(Pode continuar fazendo perguntas ou digite sair para voltar ao menu)_")
                estado['mode'] = 'IA'
                estado['pergunta_pendente'] = None
                estado['sql_pendente'] = None
            else:
                background_tasks.add_task(enviar_mensagem_menu, telefone_completo, "Por favor, responda com *1* para Sim ou *2* para Não.")
            
        elif estado['mode'] == 'IA':
            print(f"\n[+] Nova Mensagem de {telefone} (Direcionando para IA): {texto_usuario}", flush=True)
            conversa_nova = estado.get('conversa_nova', True)
            background_tasks.add_task(chamar_ia, telefone_completo, telefone, texto_usuario, conversa_nova)
            estado['conversa_nova'] = False
        
        return {"status": "processing"}
        
    return {"status": "ignored"}

@app.get("/")
def home():
    return {"status": "Middleware WAHA -> IA Ativo!"}

if __name__ == "__main__":
    print("Iniciando o middleware na porta 8000...")
    uvicorn.run("main:app", host="0.0.0.0", port=8000)
