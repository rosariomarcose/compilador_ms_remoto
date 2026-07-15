import os
import subprocess
import sys
import re
import yaml
import paramiko
import socket
from scp import SCPClient

def ler_variaveis_env(arquivo_env):
    variaveis = {}
    try:
        with open(arquivo_env, "r") as env:
            for linha in env:
                linha = linha.strip()
                if linha and not linha.startswith("#"):
                    chave, valor = linha.split("=", 1)
                    chave = chave.strip()
                    valor = valor.strip()
                    if valor.startswith('"') and valor.endswith('"'):
                        valor = valor[1:-1]
                    elif valor.startswith("'") and valor.endswith("'"):
                        valor = valor[1:-1]
                    variaveis[chave] = valor
        return variaveis
    except Exception as e:
        print(f"❌ ERRO ao ler o arquivo .env: {e}")
        sys.exit(1)

def criar_env_remoto(variaveis_env, branch):
    env_template = f"""# Variáveis de banco:
TAG="{branch}"
PORTA_BD="{variaveis_env.get('PORTA_BD', '3306')}"
HOST_BD="{variaveis_env.get('HOST_BD', 'mysql')}"
NOME_BD="{variaveis_env.get('NOME_BD', 'bd_banco')}"
USUARIO_BD="{variaveis_env.get('USUARIO_BD', 'root')}"
SENHA_BD="{variaveis_env.get('SENHA_BD', 'root')}"

# Timezone padrão
TZ="{variaveis_env.get('TZ', 'America/Sao_Paulo')}"
"""
    return env_template

def atualizar_env_remoto(ssh_client, remote_env_path, variaveis_env, branch):
    stdin, stdout, stderr = ssh_client.exec_command(f"test -f {remote_env_path} && echo 'exists' || echo 'notfound'")
    exists = stdout.read().decode().strip()

    if exists == 'notfound':
        print("📝 Criando novo .env remoto...")
        env_content = criar_env_remoto(variaveis_env, branch)
        executar_comando_ssh(ssh_client, f"cat << 'EOF' > {remote_env_path}\n{env_content}\nEOF")
        return

    print("📝 Atualizando .env remoto existente...")

    stdin, stdout, stderr = ssh_client.exec_command(f"grep -E '^(TAG|BRANCH)=' {remote_env_path}")
    var_existente = stdout.read().decode().strip()
    if var_existente:
        if var_existente.startswith("TAG="):
            ssh_client.exec_command(f"sed -i 's/^TAG=.*/TAG=\"{branch}\"/' {remote_env_path}")
        elif var_existente.startswith("BRANCH="):
            ssh_client.exec_command(f"sed -i 's/^BRANCH=.*/BRANCH=\"{branch}\"/' {remote_env_path}")
    else:
        ssh_client.exec_command(f"echo 'TAG=\"{branch}\"' >> {remote_env_path}")

    variaveis_padrao = {
        "PORTA_BD": variaveis_env.get('PORTA_BD', '3306'),
        "HOST_BD": variaveis_env.get('HOST_BD', 'mysql'),
        "NOME_BD": variaveis_env.get('NOME_BD', 'bd_banco'),
        "USUARIO_BD": variaveis_env.get('USUARIO_BD', 'root'),
        "SENHA_BD": variaveis_env.get('SENHA_BD', 'root'),
        "TZ": variaveis_env.get('TZ', 'America/Sao_Paulo'),
    }

    for chave, valor in variaveis_padrao.items():
        stdin, stdout, stderr = ssh_client.exec_command(f"grep -E '^{chave}=' {remote_env_path}")
        if stdout.read().decode().strip() == "":
            ssh_client.exec_command(f"echo '{chave}=\"{valor}\"' >> {remote_env_path}")
            print(f"   ➕ Adicionada variável {chave}")

def verificar_docker():
    try:
        result = subprocess.run(['docker', '--version'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if result.returncode != 0:
            print("❌ ERRO: Docker não encontrado no PATH.")
            sys.exit(1)
        print(f"✅ Docker versão {result.stdout.strip()} verificado com sucesso.")
        result = subprocess.run(['docker', 'info'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if result.returncode != 0:
            print("❌ ERRO: Docker daemon não está em execução.")
            sys.exit(1)
    except Exception as e:
        print(f"❌ ERRO ao verificar Docker: {e}")
        sys.exit(1)

def extrair_imagem_base(dockerfile_path):
    try:
        with open(dockerfile_path, "r") as f:
            for linha in f:
                linha = linha.strip()
                if not linha or linha.startswith("#"):
                    continue
                if linha.upper().startswith("FROM"):
                    partes = linha.split()
                    if len(partes) >= 2:
                        imagem = partes[1]
                        if " AS " in linha:
                            imagem = imagem.split(" AS ")[0]
                        return imagem
                    else:
                        return None
        return None
    except Exception as e:
        print(f"❌ ERRO ao ler Dockerfile original: {e}")
        sys.exit(1)

def extrair_jar_name(dockerfile_path):
    try:
        with open(dockerfile_path, "r") as f:
            for linha in f:
                linha = linha.strip()
                if not linha or linha.startswith("#"):
                    continue
                if "COPY" in linha and "target/" in linha and ".jar" in linha:
                    match = re.search(r'([^/\s]+\.jar)', linha)
                    if match:
                        return match.group(1)
        return None
    except Exception as e:
        print(f"❌ ERRO ao extrair JAR_NAME do Dockerfile: {e}")
        sys.exit(1)

def gerar_dockerfile(base_dir, projeto):
    original_dockerfile = os.path.join(base_dir, projeto, "Dockerfile")
    if not os.path.isfile(original_dockerfile):
        print(f"❌ ERRO: Dockerfile original não encontrado em {original_dockerfile}")
        sys.exit(1)

    imagem_base = extrair_imagem_base(original_dockerfile)
    if not imagem_base:
        print(f"❌ ERRO: Não foi possível extrair a imagem base do Dockerfile de {projeto}")
        sys.exit(1)
    print(f"🔍 Imagem base detectada: {imagem_base}")

    jar_name = extrair_jar_name(original_dockerfile)
    if not jar_name:
        print(f"❌ ERRO: Não foi possível extrair o nome do JAR do Dockerfile de {projeto}")
        sys.exit(1)
    print(f"🔍 JAR_NAME detectado: {jar_name}")

    with open(original_dockerfile, "r") as f:
        linhas_originais = f.readlines()

    novo_conteudo = []
    encontrou_primeiro_from = False
    indice_copy = -1
    destino_copy = None

    for i, linha in enumerate(linhas_originais):
        linha_strip = linha.strip()
        if not encontrou_primeiro_from:
            if linha_strip.upper().startswith("FROM"):
                encontrou_primeiro_from = True
                continue
        else:
            if "COPY" in linha and "target/" in linha and ".jar" in linha:
                match = re.search(r'COPY\s+.*?\.jar\s+(.+)$', linha_strip, re.IGNORECASE)
                if match:
                    destino_copy = match.group(1).strip()
                else:
                    partes = linha_strip.split()
                    if len(partes) >= 3:
                        destino_copy = partes[-1]
                indice_copy = i
                continue
            novo_conteudo.append(linha)

    if indice_copy == -1:
        print(f"⚠️  Aviso: Não foi encontrada linha COPY com target/ e .jar no Dockerfile de {projeto}. O COPY será mantido como está.")
        with open(os.path.join(base_dir, "Dockerfile"), "w") as f:
            f.writelines(linhas_originais)
        return jar_name

    if "alpine" in imagem_base.lower():
        install_maven = "RUN apk add --no-cache openjdk17 maven"
    else:
        install_maven = "RUN apt-get update && apt-get install -y --no-install-recommends openjdk-17-jdk maven && rm -rf /var/lib/apt/lists/*"

    stage_build = f"""FROM {imagem_base} AS stage-build

WORKDIR /build

{install_maven}

COPY core/ ./core/
RUN cd core && mvn clean install

COPY {projeto}/ ./{projeto}/
RUN cd {projeto} && mvn clean package -DskipTests=true

"""
    final_stage = f"FROM {imagem_base}\n"
    novo_copy = f"COPY --from=stage-build /build/{projeto}/target/{jar_name} {destino_copy}\n"

    conteudo_final = []
    conteudo_final.append(stage_build)
    conteudo_final.append(final_stage)

    for i, linha in enumerate(linhas_originais):
        if i == indice_copy:
            conteudo_final.append(novo_copy)
        else:
            if i == 0 and linhas_originais[0].strip().upper().startswith("FROM"):
                continue
            conteudo_final.append(linha)

    dockerfile_path = os.path.join(base_dir, "Dockerfile")
    with open(dockerfile_path, "w") as f:
        f.writelines(conteudo_final)

    print(f"✅ Dockerfile gerado com sucesso para o projeto {projeto} (base: {imagem_base}).")
    return jar_name

def ler_imagem_do_compose(projeto, compose_path, branch):
    try:
        with open(compose_path, "r") as file:
            compose = yaml.safe_load(file)
            if projeto in compose["services"]:
                imagem = compose["services"][projeto].get("image")
                if imagem:
                    if '${TAG}' in imagem:
                        imagem = imagem.replace('${TAG}', branch)
                    elif '$TAG' in imagem:
                        imagem = imagem.replace('$TAG', branch)
                    if '${BRANCH}' in imagem:
                        imagem = imagem.replace('${BRANCH}', branch)
                    elif '$BRANCH' in imagem:
                        imagem = imagem.replace('$BRANCH', branch)
                    return imagem
                else:
                    return None
            else:
                return None
    except Exception as e:
        print(f"❌ ERRO ao ler docker-compose.yaml para obter imagem: {e}")
        sys.exit(1)

def atualizar_branch_no_env(branch):
    try:
        if not os.path.exists(ENV_FILE):
            print(f"❌ ERRO: Arquivo .env não encontrado em {ENV_FILE}.")
            sys.exit(1)

        with open(ENV_FILE, "r") as env:
            linhas = env.readlines()

        with open(ENV_FILE, "w") as env:
            for linha in linhas:
                if "=" not in linha or linha.strip().startswith("#"):
                    env.write(linha)
                    continue
                chave, _ = linha.split("=", 1)
                chave = chave.strip()
                if chave in ["BRANCH", "TAG"]:
                    env.write(f"{chave}={branch}\n")
                else:
                    env.write(linha)

        print(f"✅ Variável BRANCH/TAG atualizada para '{branch}' no arquivo .env local.")
    except Exception as e:
        print(f"❌ ERRO ao atualizar o arquivo .env: {e}")
        sys.exit(1)

def exportar_imagem_docker(docker_image, output_path):
    try:
        tar_path = os.path.join(output_path, f"{docker_image.replace('/', '_').replace(':', '_')}.tar")
        print(f"📤 Exportando imagem {docker_image} para {tar_path}...")
        result = subprocess.run(["docker", "save", "-o", tar_path, docker_image], text=True, capture_output=True)
        if result.returncode != 0:
            print(f"❌ ERRO ao exportar a imagem {docker_image}: {result.stderr}")
            sys.exit(1)
        print(f"✅ Imagem exportada com sucesso.")
        return tar_path
    except Exception as e:
        print(f"❌ ERRO ao exportar imagem Docker: {e}")
        sys.exit(1)

def executar_comando_ssh(ssh_client, comando):
    try:
        stdin, stdout, stderr = ssh_client.exec_command(comando)
        exit_status = stdout.channel.recv_exit_status()
        output = stdout.read().decode().strip()
        error = stderr.read().decode().strip()

        if exit_status != 0:
            print(f"❌ ERRO ao executar comando '{comando}': {error}")
            sys.exit(1)

        if output:
            print(f"ℹ️ {output}")
    except Exception as e:
        print(f"❌ ERRO ao executar comando SSH: {e}")
        sys.exit(1)

def git_checkout(branch):
    result = subprocess.run(
        f"git checkout {branch}", shell=True, text=True, capture_output=True
    )
    if result.returncode != 0:
        print(f"⚠️  Falha ao fazer checkout de '{branch}': {result.stderr.strip()}")
        return False
    return True

def git_checkout_and_pull(branch, remote="origin"):
    if not git_checkout(branch):
        return False
    result = subprocess.run(
        f"git pull --ff-only {remote} {branch}",
        shell=True,
        text=True,
        capture_output=True
    )
    if result.returncode != 0:
        print(f"❌ ERRO ao dar git pull em '{branch}': {result.stderr.strip()}")
        return False
    print(f"✅ Branch '{branch}' atualizada com sucesso (git pull).")
    return True

def git_fetch():
    subprocess.run(
        "git fetch --all --prune",
        shell=True,
        text=True,
        capture_output=True
    )

def gerenciar_repositorio(projeto, branch, base_dir):
    projeto_dir = os.path.join(base_dir, projeto)
    homolog = "homolog"
    repo_url = f"git@github.com:{GIT_REPO_USER}/{projeto}.git"

    if not os.path.exists(os.path.join(projeto_dir, ".git")):
        print(f"\n📦 Clonando projeto {projeto}...")
        clone = subprocess.run(
            f'git clone "{repo_url}" "{projeto_dir}"',
            shell=True, text=True, capture_output=True
        )
        if clone.returncode != 0:
            print(f"❌ ERRO ao clonar {projeto}: {clone.stderr}")
            sys.exit(1)

        os.chdir(projeto_dir)
        git_fetch()

        print(f"🔀 Tentando checkout + pull da branch destino '{branch}'...")
        if not git_checkout_and_pull(branch):
            print(f"⚠️  Branch '{branch}' indisponível ou com erro de pull. Tentando 'homolog'...")
            if not git_checkout_and_pull(homolog):
                print(f"❌ ERRO: Não foi possível atualizar a branch '{homolog}' no repositório {projeto}.")
                sys.exit(1)

        os.chdir(base_dir)
        return

    print(f"\n🔄 Repositório {projeto} encontrado. Atualizando...")
    os.chdir(projeto_dir)

    git_fetch()

    print(f"🔀 Tentando checkout + pull da branch destino '{branch}'...")
    if not git_checkout_and_pull(branch):
        print(f"⚠️  Falha no checkout/pull de '{branch}'. Tentando fallback para '{homolog}'...")
        if not git_checkout_and_pull(homolog):
            print(f"❌ ERRO: Não foi possível atualizar a branch '{homolog}' em {projeto}.")
            sys.exit(1)
        print(f"ℹ️ Continuando o processo em '{homolog}' para o projeto {projeto}.")

    os.chdir(base_dir)

BASE_DIR = os.getcwd()
ENV_FILE = os.path.join(BASE_DIR, ".env")
COMPOSE_PATH = os.path.join(BASE_DIR, "docker-compose.yaml")
EXPORT_DIR = os.path.join(BASE_DIR, "exported_images")

if not os.path.exists(EXPORT_DIR):
    os.makedirs(EXPORT_DIR)

variaveis_env = ler_variaveis_env(ENV_FILE)

GIT_REPO_USER = variaveis_env.get("USUARIO_GIT") or os.getenv("USUARIO_GIT")
GITHUB_USER = variaveis_env.get("USUARIO_GITHUB") or os.getenv("USUARIO_GITHUB")

if not GIT_REPO_USER:
    print("❌ ERRO: USUARIO_GIT não definido no .env nem no ambiente.")
    sys.exit(1)
if not GITHUB_USER:
    print("❌ ERRO: USUARIO_GITHUB não definido no .env nem no ambiente.")
    sys.exit(1)

GIT_REPO_BASE = f"git@github.com:{GIT_REPO_USER}/"
CORE_BRANCH = "dev"

REMOTE_HOST = variaveis_env.get("REMOTE_HOST")
REMOTE_USER = variaveis_env.get("REMOTE_USER")
REMOTE_PASSWORD = variaveis_env.get("REMOTE_PASSWORD")
REMOTE_SSH_KEY = variaveis_env.get("REMOTE_SSH_KEY")
REMOTE_PRIVATE_KEY = variaveis_env.get("REMOTE_PRIVATE_KEY")
REMOTE_COMPOSE_DIR = variaveis_env.get("REMOTE_COMPOSE_DIR")

if not REMOTE_HOST or not REMOTE_USER or not REMOTE_COMPOSE_DIR:
    print("❌ ERRO: Variáveis REMOTE_HOST, REMOTE_USER e REMOTE_COMPOSE_DIR devem estar definidas no .env.")
    sys.exit(1)

REMOTE_COMPOSE_DIR = REMOTE_COMPOSE_DIR.replace("\\", "/").rstrip("/")
REMOTE_BUILD_DIR = f"{REMOTE_COMPOSE_DIR}/build"

verificar_docker()

projetos = input("📋 Informe os projetos (separados por espaço): ").strip().split()
branch = input("🌿 Informe a branch (default = homolog): ").strip() or "homolog"

atualizar_branch_no_env(branch)
variaveis_env = ler_variaveis_env(ENV_FILE)

core_dir = os.path.join(BASE_DIR, "core")

if not os.path.exists(core_dir):
    print("\n📦 Clonando core...")
    clone = subprocess.run(
        f'git clone "{GIT_REPO_BASE}core.git" "{core_dir}"',
        shell=True, text=True, capture_output=True
    )
    if clone.returncode != 0:
        print(f"❌ ERRO ao clonar core: {clone.stderr}")
        sys.exit(1)

    os.chdir(core_dir)
    git_fetch()
    if not git_checkout_and_pull(CORE_BRANCH):
        print(f"❌ ERRO ao atualizar core na branch '{CORE_BRANCH}'.")
        sys.exit(1)
    os.chdir(BASE_DIR)
else:
    print("\n🔄 Atualizando core...")
    os.chdir(core_dir)
    git_fetch()
    if not git_checkout_and_pull(CORE_BRANCH):
        print(f"❌ ERRO ao atualizar core na branch '{CORE_BRANCH}'.")
        sys.exit(1)
    os.chdir(BASE_DIR)

print("✅ Core atualizado.")

print("\n🔌 Conectando ao servidor remoto...")
ssh_client = paramiko.SSHClient()
ssh_client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

try:
    # 1. Se houver REMOTE_SSH_KEY (RSA antigo)
    if REMOTE_SSH_KEY:
        private_key = paramiko.RSAKey.from_private_key_file(REMOTE_SSH_KEY)
        ssh_client.connect(REMOTE_HOST, username=REMOTE_USER, pkey=private_key)
        print("🔑 Conectado via chave RSA (REMOTE_SSH_KEY).")
    # 2. Se houver REMOTE_PRIVATE_KEY (caminho para chave privada)
    elif REMOTE_PRIVATE_KEY:
        try:
            private_key = paramiko.RSAKey.from_private_key_file(REMOTE_PRIVATE_KEY)
        except FileNotFoundError:
            print(f"❌ ERRO: Arquivo de chave privada não encontrado em '{REMOTE_PRIVATE_KEY}'. Verifique o caminho.")
            sys.exit(1)
        except paramiko.SSHException:
            # Se não for RSA, tenta Ed25519
            try:
                private_key = paramiko.Ed25519Key.from_private_key_file(REMOTE_PRIVATE_KEY)
            except FileNotFoundError:
                print(f"❌ ERRO: Arquivo de chave privada não encontrado em '{REMOTE_PRIVATE_KEY}'. Verifique o caminho.")
                sys.exit(1)
            except paramiko.SSHException:
                print("❌ ERRO: Não foi possível carregar a chave privada. Verifique o formato (RSA ou Ed25519).")
                sys.exit(1)
        ssh_client.connect(REMOTE_HOST, username=REMOTE_USER, pkey=private_key)
        print("🔑 Conectado via chave privada (REMOTE_PRIVATE_KEY).")
    # 3. Caso contrário, usa senha
    else:
        ssh_client.connect(REMOTE_HOST, username=REMOTE_USER, password=REMOTE_PASSWORD)
        print("🔑 Conectado com senha.")

    print("✅ Conexão SSH estabelecida.")

    executar_comando_ssh(
        ssh_client,
        f"if [ -d {REMOTE_COMPOSE_DIR} ]; then echo 'Diretório remoto {REMOTE_COMPOSE_DIR} ok'; "
        f"else echo 'Diretório remoto {REMOTE_COMPOSE_DIR} NÃO existe'; exit 1; fi"
    )

    executar_comando_ssh(ssh_client, f"mkdir -p {REMOTE_BUILD_DIR}")

    remote_env_path = f"{REMOTE_COMPOSE_DIR}/.env"
    atualizar_env_remoto(ssh_client, remote_env_path, variaveis_env, branch)

    remote_compose_path = f"{REMOTE_COMPOSE_DIR}/docker-compose.yaml"
    stdin, stdout, stderr = ssh_client.exec_command(f"test -f {remote_compose_path} && echo 'exists' || echo 'notfound'")
    compose_exists = stdout.read().decode().strip()

    if compose_exists == 'notfound':
        print("📤 Enviando docker-compose.yaml para o servidor remoto...")
        with SCPClient(ssh_client.get_transport()) as scp_once:
            scp_once.put(COMPOSE_PATH, remote_path=REMOTE_COMPOSE_DIR)
    else:
        print("ℹ️ docker-compose.yaml já existe no remoto, mantendo o existente.")

    with SCPClient(ssh_client.get_transport()) as scp:
        for projeto in projetos:
            gerenciar_repositorio(projeto, branch, BASE_DIR)

            projeto_dir = os.path.join(BASE_DIR, projeto)
            os.chdir(projeto_dir)

            jar_name = gerar_dockerfile(BASE_DIR, projeto)
            if not jar_name:
                print(f"❌ ERRO: Não foi possível obter o JAR_NAME para o projeto {projeto}.")
                sys.exit(1)

            docker_image = ler_imagem_do_compose(projeto, COMPOSE_PATH, branch)
            if not docker_image:
                imagem_nome = projeto.replace("-", "")
                docker_image = f"{GITHUB_USER}/ms-{imagem_nome}:{branch}"
                print(f"⚠️  Imagem não definida no compose, usando fallback: {docker_image}")
            else:
                print(f"🔍 Nome da imagem obtido do compose: {docker_image}")

            print(f"\n🐳 Build da imagem Docker: {docker_image}")
            result = subprocess.run(
                ["docker", "build", "-t", docker_image, "-f", f"{BASE_DIR}/Dockerfile", BASE_DIR],
                text=True,
                capture_output=True
            )
            if result.returncode != 0:
                print(f"❌ ERRO ao construir imagem: {result.stderr}")
                sys.exit(1)

            tar_file = exportar_imagem_docker(docker_image, EXPORT_DIR)

            print(f"📤 Enviando {tar_file} para o servidor remoto ({REMOTE_BUILD_DIR})...")
            scp.put(tar_file, remote_path=REMOTE_BUILD_DIR)

            tar_name = os.path.basename(tar_file)
            remote_tar = f"{REMOTE_BUILD_DIR}/{tar_name}"

            if os.path.exists(tar_file):
                os.remove(tar_file)
                print(f"🗑️ Arquivo local {tar_file} removido.")

            print(f"📥 Executando docker load da imagem {remote_tar} no servidor remoto...")
            executar_comando_ssh(ssh_client, f"docker load -i {remote_tar}")

            print(f"🗑️ Removendo arquivo .tar remoto {remote_tar}...")
            executar_comando_ssh(ssh_client, f"rm -f {remote_tar}")

            print(f"♻️ Recriando serviço {projeto} com a nova imagem...")
            executar_comando_ssh(
                ssh_client,
                f"cd {REMOTE_COMPOSE_DIR} && docker compose -f {remote_compose_path} up -d --no-deps --force-recreate {projeto}"
            )

            os.chdir(BASE_DIR)

    print("\n🚀 Deploy finalizado com sucesso!")

except socket.gaierror as e:
    print(f"❌ ERRO: Não foi possível resolver o hostname '{REMOTE_HOST}'. Verifique a variável REMOTE_HOST no .env (remova aspas se houver).")
    sys.exit(1)
except Exception as e:
    print(f"❌ ERRO no deploy remoto: {e}")
    sys.exit(1)

finally:
    if 'ssh_client' in locals():
        ssh_client.close()

input("Pressione Enter para sair...")