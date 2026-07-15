# Compilador Java para Microsserviços - Ambientes ADS

**Autor:** Marcos Rosário
**Criado em:** 24/03/2025
**Última atualização:** 14/07/2026

## Descrição

Esta ferramenta automatiza o processo de **build** e **deploy** de microsserviços Java em ambientes ADS.

O objetivo é agilizar testes e validações em servidores remotos, permitindo publicar imagens Docker sem a necessidade de enviá-las para um registro como o Docker Hub. Isso reduz significativamente o tempo entre a compilação e a disponibilização da aplicação para testes.

Além disso, o processo utiliza o **Maven apenas durante a etapa de build**. Em produção, o container final não depende do Maven instalado, resultando em imagens menores, mais seguras e com menos dependências.

---

## Pré-requisitos

Atualize o `pip` e instale as dependências necessárias:

```bash
python.exe -m pip install --upgrade pip
pip install pyyaml paramiko scp
```

---

## Configuração

Antes de executar a ferramenta, configure o arquivo `.env` com as informações do servidor remoto onde o deploy será realizado.

Exemplo de parâmetros:

* `REMOTE_HOST`
* `REMOTE_USER`
* `REMOTE_PATH`
* Demais variáveis necessárias para o ambiente.

---

## Como utilizar

Execute o script:

```bash
python app-ms-build-docker.py
```

Durante a execução serão solicitadas as seguintes informações:

1. Os microsserviços que deverão ser compilados e implantados.
2. A branch correspondente à tarefa.

**Exemplo:**

```
Projeto: api-nova
Branch: BUG-01
```

---

## Fluxo de execução

Para cada projeto informado, o script executa automaticamente as seguintes etapas:

1. Compila o projeto utilizando Maven.
2. Gera a imagem Docker.
3. Transfere a imagem para o servidor definido em `REMOTE_HOST`.
4. Carrega a imagem no servidor remoto.
5. Atualiza ou inicia o container correspondente.

Quando mais de um projeto é informado, o processo ocorre **sequencialmente**, concluindo todo o ciclo de **build** e **deploy** de um projeto antes de iniciar o próximo.

---

## Observações

* Não é necessário publicar imagens em um registry (Docker Hub, Harbor, etc.) para realizar testes.
* O processo foi desenvolvido para acelerar implantações em ambientes internos.
* A utilização de um build em múltiplos estágios permite que o Maven seja usado apenas durante a compilação, mantendo a imagem final mais enxuta.
* Caso ocorra alguma falha durante o processamento de um projeto, os projetos seguintes não serão iniciados até que o problema seja resolvido.
