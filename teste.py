import os
import requests
import time
from dotenv import load_dotenv

load_dotenv()

WAHA_URL = os.getenv('TESTE_WAHA_URL', "http://localhost:3001")
SESSION_NAME = "assistente"
WAHA_TOKEN = os.getenv('TESTE_WAHA_TOKEN', "sua_apikey")
HEADERS = {
    "X-Api-Key": WAHA_TOKEN,
    "Authorization": f"Bearer {WAHA_TOKEN}",
    "Content-Type": "application/json"
}

print("1. Mandando ligar o motor do WhatsApp (WAHA)...")
url_start = f"{WAHA_URL}/api/sessions/start"
payload = {
    "name": SESSION_NAME,
    "config": {
        "webhooks": [
            {
                "url": "http://localhost:8000/webhook/waha",
                "events": [
                    "message",
                    "message.any"
                ]
            }
        ]
    }
}

try:
    requests.post(url_start, headers=HEADERS, json=payload, timeout=10)
    print("Sessão iniciada!")
    
    print("\n2. Buscando o QR Code...")
    url_qr = f"{WAHA_URL}/api/sessions/{SESSION_NAME}/auth/qr"
    
    for tentativa in range(45):
        time.sleep(2)
        resp = requests.get(url_qr, headers=HEADERS)
        
        if resp.status_code == 200:
            dados = resp.json()
            # WAHA costuma retornar algo como {"data": "data:image/png;base64,..."} ou semelhante
            if "data" in dados or "qr" in dados:
                base_64 = dados.get("data", dados.get("qr", ""))
                
                # Corrige caso não venha com o prefixo
                if not base_64.startswith("data:image"):
                    base_64 = f"data:image/png;base64,{base_64}"
                    
                html_content = f"""
                <html>
                    <body style="display:flex; justify-content:center; align-items:center; height:100vh; background:#222;">
                        <div style="background:white; padding:20px; border-radius:10px;">
                            <img src="{base_64}" width="300" height="300" />
                        </div>
                    </body>
                </html>
                """
                with open("qrcode_whatsapp.html", "w", encoding="utf-8") as f:
                    f.write(html_content)
                print("\nSUCESSO! O arquivo 'qrcode_whatsapp.html' foi criado.")
                break
        
        elif resp.status_code == 404:
            print("Esperando WhatsApp inicializar...")
        else:
            print(f"Erro inesperado: Status {resp.status_code} - {resp.text}")
            
    else:
        print("\nQR Code não gerado a tempo, verifique o servidor.")
        
except Exception as e:
    print(f"Erro: {e}")