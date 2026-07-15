# Compilador Java para Microsserviços - Ambientes ADS

**Autor:** Marcos Rosário
**Criado em:** 24/03/2025
**Última atualização:** 15/07/2026

## Descrição

Esta ferramenta automatiza o processo de **build** e **deploy** de microsserviços Java em ambientes ADS.

O objetivo é agilizar testes e validações em servidores remotos, permitindo publicar imagens Docker diretamente no servidor de destino, sem a necessidade de enviá-las para um registry como Docker Hub ou Harbor.

O processo utiliza o **Maven apenas durante a etapa de compilação**, dispensando sua instalação na imagem final. Como resultado, os containers ficam menores, mais leves e com menos dependências.

---

## Pré-requisitos

Atualize o `pip` e instale as dependências necessárias:

```bash
python.exe -m pip install --upgrade pip
pip install pyyaml paramiko scp
```

---

## Configuração

Antes de executar o script, crie ou configure o arquivo `.env` com os dados do servidor onde o deploy será realizado.

Exemplo:

```env
REMOTE_HOST="192.168.0.209"
REMOTE_USER="root"
REMOTE_PASSWORD="sua_senha"
REMOTE_PRIVATE_KEY="C:\\Users\user\\.ssh\\id_rsa"
REMOTE_COMPOSE_DIR="/opt/microsservicos/"
```

### Descrição das variáveis

| Variável             | Descrição                                                                             |
| -------------------- | ------------------------------------------------------------------------------------- |
| `REMOTE_HOST`        | Endereço IP ou hostname do servidor remoto.                                           |
| `REMOTE_USER`        | Usuário utilizado para conexão via SSH.                                               |
| `REMOTE_PASSWORD`    | Senha do usuário SSH.                                                                 |
| `REMOTE_PRIVATE_KEY=`| Chave privada do usuário SSH.                                                         |
| `REMOTE_COMPOSE_DIR` | Diretório onde estão localizados os arquivos `docker-compose.yml` dos microsserviços. |

> **Importante:** Não versionar o arquivo `.env` contendo credenciais reais.

---

## Como utilizar

Execute o script:

```bash
python app-ms-build-docker.py
```

Durante a execução serão solicitadas as seguintes informações:

1. Microsserviço(s) que deseja publicar.
2. Branch correspondente à tarefa.

Exemplo:

```text
Projeto: api-nova
Branch: BUG-01
```

---

## Fluxo de execução

Para cada projeto informado, o script executa automaticamente as seguintes etapas:

1. Compila o projeto utilizando Maven.
2. Gera a imagem Docker.
3. Exporta a imagem.
4. Transfere a imagem para o servidor configurado em `REMOTE_HOST`.
5. Importa a imagem no servidor remoto.
6. Atualiza ou inicia o container correspondente utilizando o ambiente localizado em `REMOTE_COMPOSE_DIR`.

Caso sejam informados vários projetos, o processo ocorre **sequencialmente**, finalizando completamente o build e o deploy de um projeto antes de iniciar o próximo.

---

## Observações

* Não é necessário utilizar Docker Hub ou outro registry para testes internos.
* Ideal para validação rápida de tarefas em servidores ADS.
* A imagem gerada para produção não contém Maven, reduzindo seu tamanho e a superfície de ataque.
* Em caso de falha durante o deploy de um projeto, o processamento é interrompido antes de iniciar o próximo, facilitando a identificação do problema.
