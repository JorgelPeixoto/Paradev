# Conversas fixadas — sincronização local

A coleta é limitada às conversas selecionadas no inventário privado do usuário. Histórico de texto visível é normalizado e unido por identidade de origem; texto igual em chats independentes não é excluído. Anexos, execuções de ferramentas, metadados de interface e capítulos permanecem nos originais. Não há equivalência nativa completa entre os três aplicativos.

O inventário, arquivos canônicos, configurações e ledger ficam no diretório privado `~/.local/share/peixoto-ia`. Nenhum conteúdo de conversa entra no Git. O serviço não executa prompts, comandos sugeridos no histórico ou chamadas a modelos.

`stage.py` lê originais sem modificá-los. `publish.py` publica uma cópia inicial no Claude Code e pelo importador oficial do Codex. `publish_peixoto.py` cria uma conversa ociosa via API local autenticada. `install_service.py` instala um LaunchAgent a cada 60 segundos, com um único worker por vez. `peixoto-sincronizar --status` mostra a situação local.

O worker aguarda o fechamento do Claude ou Codex antes de ler e atualizar seu histórico nativo. No Claude, acrescenta mensagens sem substituir o arquivo original e troca somente as fixações selecionadas, com backup da configuração. No Codex, importa um novo snapshot validado antes de substituir a fixação pela API oficial; a cópia anterior continua disponível e sai apenas dos fixados, sem arquivamento automático. Essa rotação é necessária porque o importador pode ignorar atualizações de uma sessão já editada no Codex. No Peixoto, o endpoint aditivo `syncHistory` só acrescenta IDs novos a uma conversa ociosa e rejeita conflitos, escopo incorreto e trabalho pendente.

O fechamento dos aplicativos é uma condição da atualização, não uma ação executada pelo worker. Não é sincronização simultânea enquanto os três estão abertos. Títulos e associações são um conjunto explicitamente selecionado; novas fixações não são incluídas automaticamente.

Verificação:

- `python3 -m unittest discover -s scripts/conversation-sync -p 'test_*.py'`
- `python3 scripts/conversation-sync/native_probe.py` — home isolado e conteúdo fictício, sem modelo; remove seus arquivos de teste no final.
- `bun test packages/chat-runtime/src/commands/commands/syncHistory.test.ts`

Para suspender: `launchctl bootout gui/$(id -u)/com.peixoto.sync-fixadas`. Os históricos e backups permanecem.
