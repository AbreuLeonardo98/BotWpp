# BotWPP - Assistente Virtual e Disparador de Mensagens via WhatsApp 🤖

Este projeto é um sistema completo em Python focado em automação de WhatsApp. Ele é projetado para atuar tanto como um **Assistente Virtual** (via FastAPI e integração com uma IA externa) quanto como um **Disparador de Mensagens em Massa** baseado em informações dinâmicas de um banco de dados SQL Server. 

O projeto utiliza a API de integração do WhatsApp (compatível com WAHA / Evolution API) para enviar e receber as mensagens.

---

## 🚀 Funcionalidades

* **Chatbot Inteligente (`main.py`)**: 
  * Construído com **FastAPI**, servindo como um webhook para receber as mensagens do WhatsApp.
  * Valida números de telefone e níveis de autorização em um banco de dados SQL Server.
  * Consulta e formata dinamicamente dados do banco (produtos, preços em diferentes canais, promoções e status de pedidos).
  * Possui controle de sessão e encaminhamento das requisições para uma Inteligência Artificial externa.

* **Disparo em Massa (`disparo_massa.py`)**: 
  * Script automatizado para ler clientes ativos no banco de dados.
  * Envia mensagens personalizadas e segmentadas (Saudações, visitas agendadas, metas, faturamentos, etc).
  * Possui lógica "Anti-Banimento", respeitando o tempo de _delay_ natural do aplicativo.

* **Autenticação via QR Code (`teste.py`)**: 
  * Script responsável por iniciar a sessão no provedor de API do WhatsApp e baixar e renderizar o QR Code em HTML localmente para leitura e conexão rápida.

---

## 🛠️ Tecnologias Utilizadas

* **Linguagem:** Python 3.10+
* **Framework Web:** FastAPI (com Uvicorn)
* **Integração de Banco de Dados:** `pyodbc` (ODBC Driver 17 for SQL Server)
* **Requisições HTTP:** `httpx` (Assíncrono no chatbot) e `requests` (Síncrono no disparador)
* **Infraestrutura Extra:** Docker & Docker Compose (para subida rápida do Evolution API e PostgreSQL de apoio)
* **Ambiente Virtual:** `venv`

---

## ⚙️ Pré-requisitos e Instalação

1. **Clone o repositório:**
   ```bash
   git clone https://github.com/seu-usuario/BotWPP.git
   cd BotWPP
   ```

2. **Crie e ative o ambiente virtual:**
   ```bash
   # Windows
   python -m venv venv
   .\venv\Scripts\activate

   # Linux/macOS
   python3 -m venv venv
   source venv/bin/activate
   ```

3. **Instale as dependências:**
   O projeto depende principalmente de:
   ```bash
   pip install fastapi uvicorn pyodbc httpx requests python-dotenv
   ```
   *(E certifique-se de ter o [ODBC Driver 17 for SQL Server](https://learn.microsoft.com/pt-br/sql/connect/odbc/download-odbc-driver-for-sql-server) instalado na sua máquina para permitir a comunicação com o banco de dados).*

4. **Configuração de Variáveis de Ambiente:**
   Crie um arquivo `.env` na raiz do projeto (use o `.env.example` como base):
   ```ini
   DB_SERVER=localhost
   DB_DATABASE=Meu_Banco
   DB_USERNAME=sa
   DB_PASSWORD=sua_senha_aqui

   WAHA_URL=http://localhost:3000
   WAHA_API_KEY=sua_waha_api_key
   ENDPOINT_IA=http://localhost:7000/wpp
   ```

---

## 💻 Como Usar

### 1. Iniciar o Banco de Dados e a API do WhatsApp (Opcional)
Se desejar subir a Evolution API via Docker, utilize o arquivo `docker-compose.yml`:
```bash
docker-compose up -d
```

### 2. Autenticar o WhatsApp
Para iniciar a sessão do WhatsApp e escanear o QR Code:
```bash
python teste.py
```
*Isto irá gerar um arquivo `qrcode_whatsapp.html` na pasta local. Basta abri-lo no navegador e escanear com o seu WhatsApp.*

### 3. Rodar o Chatbot (Webhook / Assistente)
```bash
uvicorn main:app --host 0.0.0.0 --port 8000
```
O webhook estará rodando na porta `8000`. Não se esqueça de configurar a sua API do WhatsApp (WAHA/Evolution) para enviar os _webhooks_ para essa porta.

### 4. Rodar o Disparo de Mensagens Diárias
Para iniciar a rotina de envios proativos aos clientes salvos no banco:
```bash
python disparo_massa.py
```

---

## 🛡️ Aviso Legal (Disclaimer)

Este projeto foi construído para **fins de estudo** e para facilitar integrações em ambientes controlados. Lembre-se sempre de respeitar os Termos de Serviço e Políticas do WhatsApp. Disparos em massa não solicitados e agressivos podem (e vão) resultar em **banimento** permanente do número associado. Use com moderação e responsabilidade.
