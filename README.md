# 🎵 Local to Spotify

Transfere suas músicas locais (MP3, M4A etc.) para playlists no Spotify, com funções de limpeza de metadados, busca inteligente e tratamento de músicas não encontradas.

---

## 📂 Estrutura

- **`extrair_metadados.py`**  
  Lê os arquivos locais (`.mp3`, `.m4a`) e extrai título, artista e nome do arquivo, salvando tudo em um JSON.

- **`organiza_nomes.py`**  
  Processa os títulos/artistas, removendo emojis, parênteses, marcações como `feat.` ou `prod.`, espaços extras etc. Gera um JSON “organizado”, pronto para ser usado na busca.

- **`main.py`**  
  Função principal que cria uma playlist no Spotify e adiciona as músicas encontradas a partir do JSON organizado. As músicas não encontradas são salvas em um novo JSON.

- **`atualizar_playlist_existente.py`**  
  Atualiza uma playlist já existente no Spotify, lendo um JSON de músicas, buscando por elas e adicionando as encontradas à playlist.

- **`busca_musicas.py`**  
  Realiza buscas usando a API do Spotify. Dado um título e/ou artista, retorna os resultados da pesquisa no terminal (padrão: 5 resultados).

- **`cria_playlist_artista.py`**  
  Filtra músicas de um artista específico dentro de uma playlist existente e cria uma nova playlist apenas com essas faixas. Útil para separar músicas de artistas favoritos.

- **`visualizar_playlist.py`**  
  Lista todas as músicas de uma playlist e permite exportá-las como `.txt` ou `.json`. Pode ser útil para migração entre plataformas ou análise pessoal.

- **`.env`**  
  Armazena as credenciais de acesso à API do Spotify (ID e secret).

- **`database/`**  
  Pasta onde ficam os arquivos `.json` com os dados extraídos, organizados ou não encontrados.

---

## 🧰 Tecnologias e dependências

Desenvolvido em **Python 3.10+**, utilizando:

- [Mutagen](https://pypi.org/project/mutagen/) – leitura de metadados de áudio
- [Spotipy](https://spotipy.readthedocs.io/) – Spotify Web API
- [dotenv](https://pypi.org/project/python-dotenv/) – variáveis de ambiente
- [FastAPI](https://fastapi.tiangolo.com/) e [Uvicorn](https://www.uvicorn.org/) – API REST

Instale com:
```bash
pip install mutagen spotipy python-dotenv
```

---

## ⚙️ Configuração

Copie o arquivo `.env.example` para `.env` e adicione:

```
SPOTIPY_CLIENT_ID=seu_id
SPOTIPY_CLIENT_SECRET=seu_secret
SPOTIPY_REDIRECT_URI=http://127.0.0.1:8000/api/v1/auth/callback
```

👉 No [Spotify Developer Dashboard](https://developer.spotify.com), crie uma app e configure a mesma URI cadastrada em `SPOTIPY_REDIRECT_URI`. Exclua o cache (`.cache`) após adicionar novos escopos.

## API REST (FastAPI)

O backend também disponibiliza a busca de músicas e a listagem de playlists pela API. Configure as três variáveis Spotify acima, cadastre a URI de callback no Spotify Developer Dashboard e instale as dependências:

```bash
pip install -r requirements.txt
```

Inicie a API na raiz do projeto:

```bash
uvicorn backend.mainApp:app --reload
```

O Swagger fica disponível em `http://127.0.0.1:8000/docs`.

### Autorização Spotify

Antes de consultar músicas ou playlists, faça uma autorização inicial:

1. Envie `GET http://127.0.0.1:8000/api/v1/auth/authorize`.
2. Abra o valor de `authorization_url` no navegador e autorize o aplicativo.
3. O Spotify redirecionará para o callback configurado; a API salvará o cache de tokens localmente.

O cache fica no arquivo `.cache` da raiz do projeto e é reutilizado entre requisições. Access Tokens e Refresh Tokens não são retornados pela API. Se o Refresh Token for revogado, a API solicita uma nova autorização; execute novamente o fluxo acima.

### Endpoints

| Método | Caminho | Parâmetros | Resposta |
| --- | --- | --- | --- |
| `GET` | `/api/v1/health` | — | Estado da API |
| `GET` | `/api/v1/musicas/buscar` | `titulo` obrigatório; `artista` opcional | Resultados ordenados pelo Jaccard existente |
| `GET` | `/api/v1/playlists` | — | Playlists do usuário autenticado |
| `POST` | `/api/v1/playlists/artista/sincronizar` | `playlist_origem` e `artista` obrigatórios; `forcar_atualizacao` opcional (padrão `false`) | Cria a playlist do artista ou adiciona as faixas ainda ausentes |
| `POST` | `/api/v1/playlists/artistas/sincronizar` | JSON com `playlist_origem`, `artistas` e `forcar_atualizacao` opcional | Sincroniza vários artistas em uma chamada e retorna o resultado de cada um |
| `GET` | `/api/v1/auth/authorize` | — | URL para autorização OAuth |
| `GET` | `/api/v1/auth/callback` | Parâmetros enviados pelo Spotify | Confirmação sem tokens |

Sincronize as músicas de um artista encontradas em uma playlist de origem:

```http
POST http://127.0.0.1:8000/api/v1/playlists/artista/sincronizar?playlist_origem=Minha%20Playlist&artista=Nome%20do%20Artista
```

As faixas da playlist de origem ficam em cache na memória por cinco minutos. Por padrão, uma sincronização reutiliza o cache válido; use `forcar_atualizacao=true` para reler a playlist imediatamente:

```http
POST http://127.0.0.1:8000/api/v1/playlists/artista/sincronizar?playlist_origem=Minha%20Playlist&artista=Nome%20do%20Artista&forcar_atualizacao=true
```

O cache é perdido quando a aplicação reinicia. A lista de playlists e as faixas da playlist de destino continuam sendo consultadas normalmente.

O nome da playlist de origem e do artista é comparado sem diferenciar maiúsculas/minúsculas. Só são selecionadas faixas com um artista exatamente correspondente; a playlist de destino tem o nome do artista e é privada. Se ela já existir, apenas as faixas ausentes são adicionadas. Nomes de playlist duplicados retornam `409`; playlist de origem inexistente ou sem faixas do artista retorna `404`.

Para sincronizar vários artistas de uma vez, envie uma lista no corpo da requisição:

```http
POST http://127.0.0.1:8000/api/v1/playlists/artistas/sincronizar
Content-Type: application/json
```

```json
{
  "playlist_origem": "Minha Playlist",
  "artistas": ["Artista A", "Artista B", "Artista C"],
  "forcar_atualizacao": false
}
```

A aplicação lê a playlist de origem uma vez e retorna o status de cada artista. Playlists de destino existentes recebem somente as faixas ausentes; faixas antigas não são removidas. Artistas sem faixas na origem ou com nomes de playlist de destino ambíguos aparecem no resultado sem interromper os demais. `criada` será `false` quando nenhuma playlist tiver sido criada; `playlist` é omitida quando não há uma playlist correspondente e informada se ela já existir.

Exemplo de busca:

```http
GET http://127.0.0.1:8000/api/v1/musicas/buscar?titulo=Nome%20da%20Musica&artista=Nome%20do%20Artista
```

Resposta:

```json
{
  "resultados": [
    {
      "id": "spotify-track-id",
      "nome": "Nome da Musica",
      "artistas": "Nome do Artista",
      "score": 1.0
    }
  ]
}
```

Exemplo de playlists:

```http
GET http://127.0.0.1:8000/api/v1/playlists
```

```json
{
  "playlists": [
    {
      "id": "spotify-playlist-id",
      "nome": "Minha Playlist",
      "total_musicas": 12
    }
  ]
}
```

### Testes

```bash
python -m unittest discover -s tests
```

No Postman, selecione o método `GET` ou `POST` e informe a URL do endpoint. Para a busca, preencha `titulo` e, opcionalmente, `artista` na aba **Params**. Para sincronizar uma playlist de artista, use `POST` e informe `playlist_origem` e `artista` na aba **Params**. Para listar playlists e consultar o health check, não são necessários parâmetros. Faça a autorização inicial pelo endpoint OAuth acima antes de testar busca ou playlists.

---

## 🚀 Como usar
### 1. Extraia os metadados das músicas locais:
```bash
python extrair_metadados.py
```
> Lê os arquivos `.mp3` ou `.m4a` da pasta e gera um JSON (`musicas.json`) com título, artista e nome do arquivo.

### 2. Organize os nomes extraídos:
```bash
python organiza_nomes.py
```
> Remove emojis, textos extras, espaços duplos, etc., gerando um novo arquivo (`musicas_nomes_organizados.json`) mais limpo para busca.

### 3. Crie uma nova playlist no Spotify com as músicas encontradas:
```bash
python main.py
```
> Utiliza o JSON organizado para buscar cada música e adicioná-las à nova playlist. As músicas não encontradas são salvas separadamente.

### 4. Adicione músicas a uma playlist existente:
```bash
python adiciona_na_playlist.py
```
> Altere o ID da playlist no código para indicar qual playlist atualizar com as músicas do JSON.

### 5. Visualize as músicas de uma playlist no Spotify:
```bash
python visualizar_playlist.py
```
> Insira o ID da sua playlist no código e visualize todas as músicas que estão nela, poderá salvar em um TXT ou Json para analisar ou até trocar para outra plataforma se desejado.

### 6. Crie uma playlist do seu artista favorito:
```bash
python cria_playlist_artista.py
```
> Separe as músicas que mais gosta daquele artista favorito. Em uma playlist com músicas de diversos artistas, será possível criar uma nova playlist apenas escrevendo o nome do artista nessa função e todas as músicas do artistas que estiverem naquela playlist, irão para uma nova playlist.

### 7. Pesquise a sua música pela API e analise os resultados:
```bash
python busca_musicas.py
```
> Colocando o título e/ou artista de uma música, será retornado pela API resultados da pesquisa juntamente com o *SCORE* do algoritmo *Jaccard* ordenado pela maior pontuação, dessa forma podemos analisar resultados e realizar testes.
---

💡 Lembre-se de configurar corretamente seu arquivo `.env` com as credenciais da API do Spotify (client ID, secret e redirect URI).


---

## 🗂️ Arquivos de saída

- `musicas.json` – dados brutos extraídos
- `musicas_nomes_organizados.json` – meta dados tratados
- `nao_encontradas.json` – músicas que não foram encontradas no Spotify (com `score` e `id`)
- `musicas_playlist.txt/json` – lista de músicas importadas

---

## 💡 Melhorias futuras

- Interface gráfica (Tkinter, Web, outros)
- Melhor heurística de similaridade (`Levenshtein`, etc.)
- Aceito sugestões :D

---

## 📄 Licença

MIT — veja o arquivo `LICENSE` para detalhes.
