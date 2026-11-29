import os
import sys
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset
from model import Red

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "client_tcp"))
import tcp

# Uso: python train.py id ip port
if len(sys.argv) < 2 or sys.argv[1] not in ("1", "2", "3"):
    sys.exit("Uso: python train.py <id_cliente 1|2|3> [ip_servidor] [puerto]")
CLIENT_ID = int(sys.argv[1])
IP = sys.argv[2] if len(sys.argv) > 2 else "127.0.0.1"
PORT = int(sys.argv[3]) if len(sys.argv) > 3 else 45000

EPOCHS = 1
BATCH_SIZE = 1
LR = 0.001
TEST_PER = 0.10
CLIENTE_TEST = 1


ruta = os.path.join(AQUI, "..", "data", "synthetic_diabetes_dataset_10000-v2.csv") 
data = np.loadtxt(ruta, delimiter=",", skiprows=1, dtype=np.float32)


np.random.default_rng(0).shuffle(data)

X = data[:, :8]
y = data[:, 8].astype(np.int64)


n_test = int(len(X) * TEST_PER)
X_train = X[:-n_test]
y_train = y[:-n_test]


media = X_train.mean(axis=0)
std = X_train.std(axis=0)
X_train = (X_train - media) / std


grupos = np.array_split(np.arange(len(X_train)), 3)
mis_indices = grupos[CLIENT_ID - 1]

X_mio = torch.from_numpy(X_train[mis_indices])
y_mio = torch.from_numpy(y_train[mis_indices])

loader = DataLoader(TensorDataset(X_mio, y_mio),batch_size=BATCH_SIZE,shuffle=True)


# aqui comenzamos a setear el modelo
torch.manual_seed(42) 
model = Red(8) 
capas = model.capas()
criterion = nn.CrossEntropyLoss()
optimizer = torch.optim.Adam(model.parameters(), lr=LR)


def evaluar(Xe, ye):
    model.eval()
    with torch.no_grad():
        logits = model(Xe)
        loss = criterion(logits, ye).item()
        acc = (logits.argmax(dim=1) == ye).float().mean().item()
    return loss, acc

def imprimir_matrices(etapa, matrices, epoch):
    print(f"\n[Cliente {CLIENT_ID}] Época {epoch} | {etapa}", flush=True)
    with np.printoptions(threshold=np.inf, precision=6):
        for i, matriz in enumerate(matrices, start=1):
            filas, columnas = matriz.shape
            print(f"Capa {i} ({filas} x {columnas})")
            print(matriz, flush=True)


for epoch in range(1, EPOCHS + 1):
    model.train()
    for batch_x, batch_y in loader:  
        optimizer.zero_grad()
        loss = criterion(model(batch_x), batch_y)
        loss.backward()
        optimizer.step()

    # [C++] Intercambio con el servidor (una vez por epoca):
    # 1) sacar las 4 matrices como float64 para C++
    mats = [c.weight.detach().numpy().astype(np.float64) for c in capas]
    # 2) abre socket, envia, espera las 4 medias, cierra socket
    medias = tcp.trasladar_matrices(IP, PORT, mats)
    # 3) reemplazar los pesos de la red por las medias
    imprimir_matrices("Promedios recibidos del servidor", medias, epoch)
    with torch.no_grad():
        for c, M in zip(capas, medias):
            c.weight.copy_(torch.from_numpy(M))

    loss_tr, acc_tr = evaluar(X_mio, y_mio)
    print(f"[Cliente {CLIENT_ID}] Epoca {epoch:2d}/{EPOCHS}  loss={loss_tr:.4f}  acc={acc_tr:.4f}")

if CLIENT_ID == CLIENTE_TEST:
    X_test = torch.from_numpy((X[-n_test:] - media) / std)
    y_test = torch.from_numpy(y[-n_test:])

    model.eval()
    with torch.inference_mode():
        pred = model(X_test).argmax(dim=1)

    tp = ((pred == 1) & (y_test == 1)).sum().item()
    fp = ((pred == 1) & (y_test == 0)).sum().item()
    fn = ((pred == 0) & (y_test == 1)).sum().item()
    print(f"Positivos reales={tp + fn}, predichos como positivos={tp + fp}, positivos acertados={tp}")

    accuracy = (pred == y_test).sum().item() / len(y_test)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0

    print(
        f"[Cliente {CLIENT_ID}] TEST (n={len(y_test)})  "
        f"accuracy={accuracy:.4f}  precision={precision:.4f}  "
        f"recall={recall:.4f}  f1={f1:.4f}"
    )

#eval final
#loss_te, acc_te = evaluar(X_test, y_test)
#print(f"\n[Cliente {CLIENT_ID}] TEST  loss={loss_te:.4f}  acc={acc_te:.4f}  (n={len(y_test)})")