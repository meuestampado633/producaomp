# MP Gestão Inteligente V8 — Atualização para o Railway

**Base:** MP Gestão Inteligente V7. A atualização usa as tabelas e os arquivos existentes, sem criar uma base nova. Não contém dados da empresa, senhas, chaves de API, certificados nem anexos reais.

## Antes de publicar

1. No Railway, abra o projeto que já roda `producaomp.up.railway.app`. Confirme que o serviço está Online e que o volume existente continua em `/data`.
2. Faça um backup do volume pela aba **Backups**, se disponível no seu plano. Confirme que terminou. O volume tem o banco SQLite e as imagens originais. Alternativamente, use o Console do serviço para executar:
   ```bash
   python backup.py --destino /data/backups
   ```
   Isso cria um ZIP de backup dentro do volume, sem substituir o banco. Para proteção contra perda do volume, mantenha também uma cópia externa privada (o ZIP contém dados pessoais). O backup inclui SQLite, imagens, planilhas e dados de integração. Não suba o ZIP de backup para o GitHub.
3. Não altere as variáveis `OPENAI_API_KEY`, `OLIST_*`, a chave de criptografia existente ou o caminho do volume. Não pressione "Delete volume", não execute o setup de administrador, não configure uma nova base.

## Atualizar pelo GitHub

1. Baixe e extraia o ZIP da V8 em uma nova pasta do computador.
2. Abra o repositório que já está conectado ao Railway: `meuestampado633/producaomp`.
3. Na branch principal (`main`), clique **Add file → Upload files**.
4. Arraste para a página **o conteúdo da pasta extraída**, não o ZIP nem a pasta externa. Os arquivos `app.py`, `db.py`, `Dockerfile`, `v8_finance.py` e a pasta `static` devem ficar na raiz do repositório, junto dos arquivos existentes. Confira que `static/v8.js` e `static/v8.css` existem no GitHub. Preserve todos os arquivos antigos necessários.
5. Faça o commit com a mensagem `Atualização MP V8 - financeiro e assistente`.
6. Acompanhe a nova implantação automática no Railway. Se não houver implantação, use a implantação pela branch principal já conectada. O Dockerfile continua iniciando `python start_railway.py`, com o volume em `/data`.
7. Quando aparecer **Online**, acesse o endereço de sempre e atualize a página (Ctrl+F5). Entre com o mesmo usuário. Confira seus pedidos antigos, as imagens e as integrações.

A migração só cria as novas tabelas `v8_order_terms` e `v8_receipts` se não existirem. Os pedidos, pagamentos de orçamentos, usuários, canais Mercado Livre e credenciais mantêm os mesmos IDs. Não é necessário restaurar backup de rotina para instalar a V8. Se ocorrer uma falha, pare e confira os logs; não apague o banco. Se voltar para V7, ela não exibirá os novos lançamentos V8; mantenha o backup e não altere pagamentos até verificar a situação.

## O que muda

### Painel financeiro (administrador)

- Vendas contratadas, recebimentos confirmados, saldo a receber na data final, ticket médio das vendas com valor registrado, orçamentos e produção.
- Filtros: este mês, mês anterior, últimos 30/90 dias, este ano ou intervalo personalizado de até 731 dias. Comparação com intervalo imediatamente anterior de mesma duração.
- Gráfico de vendas e recebimentos, formas de recebimento, lista dos 50 maiores saldos com acesso ao pedido.
- Vendas do Mercado Livre importadas do Olist aparecem separadamente; os valores brutos vêm do total explícito informado no pedido remoto. Registros V7 antigos precisam ser sincronizados novamente para obter o total. Os canais e os filtros de produção continuam funcionando.
- A soma de vendas locais contabiliza um orçamento convertido uma única vez, pelo valor contratado no orçamento. Propostas sem entrada não entram em vendas. Arquivar não é cancelar: registros arquivados continuam no histórico financeiro.
- Vendas por data de cadastro do pedido direto ou da confirmação da entrada de orçamento; recebimentos por data do pagamento registrado. Pagamentos legados sem data não são atribuídos artificialmente aos períodos passados. Pedidos sem preço não contam como pagos. O histórico reflete as informações cadastradas; o app não busca movimentos bancários automaticamente.
- Não calcula lucro, despesas operacionais, taxas de marketplace, repasses líquidos, devoluções financeiras, tributos ou conciliação bancária. Não é um substituto da contabilidade.

### Pagamentos em pedidos

- No cadastro de pedido direto, informe o preço de cada item, desconto, condição negociada e vencimento do saldo.
- Depois de salvar, na seção **Financeiro do pedido**, registre cada recebimento efetivo, com valor, data, forma e referência. O status passa por Pendente, Parcial ou Pago.
- O saldo é calculado em centavos, não permite receber além do total nem reduzir a venda para abaixo do montante recebido. Apenas administradores dão baixa e corrigem lançamentos.
- A ação **Corrigir** anula um lançamento incorreto, guardando motivo no histórico e recalculando os totais. Não devolve dinheiro ao cliente nem executa estorno.
- Pedidos gerados por orçamento continuam usando o fluxo de entrada e entrega 50/50 já existente; é possível informar a data real do recebimento. Não registre o mesmo pagamento em duplicidade.
- NF-e continua opcional, mediante confirmação manual; as variáveis e o bloqueio fiscal permanecem inalterados.

### Assistente MP

- A nova aba Assistente IA permite iniciar pedido/orçamento; as telas de criação também têm o botão **Iniciar conversa**. Em licitações, o assistente abre pelo botão de extração.
- Cole texto, anexe arquivo ou cole imagem da área de transferência. A prévia aparece na conversa. Também dá para enviar uma correção após a resposta. Uma solicitação interpreta um arquivo por vez (máximo 10 MB); as mensagens e sugestões anteriores da sessão servem de contexto. Não há histórico persistente de conversa.
- Ao interpretar pedidos, o assistente extrai as condições e datas de pagamento expressamente informadas. Nenhum recebimento é registrado pela IA. Confira datas, valores, quantidades e demais dados.
- **Correção de anexos:** o arquivo original JPG/PNG/WEBP enviado à IA fica disponível na prévia. Escolha a qual item vinculá-lo (ou todos os itens); clique em Aplicar ao formulário. O sistema envia a imagem original ao armazenamento de imagens já existente e associa o ID ao item. Confira a miniatura no formulário e só então clique em **Salvar Pedido/Orçamento**. Ao reabrir, a imagem deve continuar no item. Você pode remover a imagem, trocar o item ou adicionar outras imagens manualmente antes de salvar. Imagens da conversa anterior à atualização que nunca foram anexadas não são recuperáveis pela V8.
- PDF e planilhas podem ser analisados; a vinculação automática corrigida nesta versão refere-se a imagens. As planilhas continuam podendo ser anexadas pelo botão Excel.
- A conversa fica na sessão atual; fechar sem aplicar descarta as sugestões. A extração usa o modelo e os limites de uso já configurados na V7. Não envia ou salva dados automaticamente no Olist.

## Verificações antes de usar em produção

- Abra um pedido antigo e confirme quantidades, etapas, referências e planilhas.
- Abra um orçamento já pago com pedido vinculado e confirme saldo correto, sem duplicidade.
- Crie um pedido de teste (com valores) e anexe uma imagem pelo Assistente MP; confira miniatura; aplique e salve. Reabra e confirme imagem. Se não quiser manter o pedido de teste, evite lançar dados fictícios financeiros na base real.
- Registre um pagamento real quando ocorrer. Compare os números do financeiro com seus comprovantes.
- Confira novamente a aba Integrações; a NF-e deve continuar opcional.

## Testes executados no desenvolvimento

```bash
python -m unittest discover -s tests -v
node tests/test_v8_frontend.js
```

A suíte Python inclui regressão V6/V7, SQLite isolado, migrações, pagamentos, duplicidade, imagem original e API Olist simulada. O teste JS verifica a aplicação da imagem ao item selecionado e a condição de pagamento. A API OpenAI e o Olist não foram acionados com chaves reais. A execução completa no navegador não foi possível nesta máquina porque o binário Chromium estava ausente; a interface precisa ser conferida após a publicação. O pacote não foi enviado ao seu GitHub nem implantado no ambiente real.
