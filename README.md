# Gerenciador de Mods — The Sims 4

Programa em Python, com interface gráfica, para listar, organizar, diagnosticar e atualizar os mods do **The Sims 4**. Ele ativa e desativa mods em lote e corrige erros comuns.

Usa só a biblioteca padrão do Python (tkinter, zipfile, urllib…), então não é preciso instalar nada.

## Funcionalidades

- **Lista todos os mods** da pasta `Mods`, em árvore por pasta ou numa lista só. Tem busca, filtros e ordenação por coluna.
- **Mostra o que cada mod é:** lê o índice interno (DBPF) dos arquivos `.package` e classifica cada um como cabelo, roupa, maquiagem, objetos, poses, gameplay (tuning), tradução etc.
- **Separa por categoria:** 🎨 Estética (CC), ⚙ Gameplay / Scripts e 📄 Outros.
- **Mostra versão, criador e link** de cada mod. Os criadores mais conhecidos já vêm com o site oficial; nos outros, o link e as notas que você cadastrar ficam salvos.
- **Verifica atualizações:** abre a página do mod, compara a versão publicada com a instalada e avisa quando a página mudou.
- **Ativa e desativa mods** movendo os arquivos para `Mods_Desativados`, sem apagar nada.
- **Marcadores (☐) para ações em lote:** desativar, ativar ou apagar vários mods de uma vez. "Apagar" manda os arquivos para a Lixeira do Windows.
- **Diagnóstico com correção automática** destes problemas:
  - mods duplicados: mantém a cópia mais nova;
  - `.ts4script` em subpasta funda demais, que o jogo não carrega;
  - arquivos `.zip`/`.rar` esquecidos dentro de `Mods`: extrai o conteúdo;
  - scripts com `.zip` sobrando no nome;
  - arquivos da Galeria (Tray) na pasta errada;
  - arquivos corrompidos ou vazios;
  - opções do jogo com mods desativados.
- **Aba "Erros do jogo":** lê os arquivos `lastException*.txt`, aponta os mods citados, isola esses mods e arquiva relatórios antigos.
- **Exporta a lista** para CSV (abre no Excel) e **limpa o cache** do jogo (`localthumbcache.package`).

## Download (sem precisar de Python)

Baixe o **`GerenciadorModsSims4.exe`** na página de [Releases](../../releases/latest) e dê dois cliques. Não precisa instalar nada.

> Na primeira vez, o Windows SmartScreen pode avisar que o app é de um "editor desconhecido", porque o executável não é assinado digitalmente. Clique em **Mais informações → Executar assim mesmo**.
>
> Na versão .exe, os dados do programa (links, notas, cache) ficam em `%APPDATA%\GerenciadorModsSims4`.

## Rodando pelo código-fonte

### Requisitos

- Windows
- Python 3.10 ou mais recente, com tkinter (já vem no instalador oficial do Python)

### Como usar

```powershell
pythonw gerenciador_mods.pyw
```

O programa encontra sozinho a pasta `Documentos\Electronic Arts\The Sims 4`. Se não encontrar, escolha a pasta pelo botão **⚙ Pasta do jogo**.

#### Atalho na área de trabalho (opcional)

```powershell
$app = (Get-Location).Path
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut("$([Environment]::GetFolderPath('Desktop'))\Gerenciador de Mods Sims 4.lnk")
$lnk.TargetPath = (Get-Command pythonw).Source
$lnk.Arguments = "`"$app\gerenciador_mods.pyw`""
$lnk.WorkingDirectory = $app
$lnk.IconLocation = "$app\icone.ico,0"
$lnk.Save()
```

## Segurança dos seus arquivos

- Desativar, isolar e corrigir só **movem** arquivos: tudo pode ser revertido pela pasta `Mods_Desativados`.
- "Apagar" usa a **Lixeira** do Windows.
- Toda ação mostra antes o que vai ser feito e pede confirmação.
- Com o jogo aberto, o programa não deixa mexer nos arquivos.

Os dados locais (`dados_mods.json`, `cache_analise.json`, `config.json`) ficam na pasta do programa e não são enviados ao repositório.

## Licença

[GPL-3.0](LICENSE)
