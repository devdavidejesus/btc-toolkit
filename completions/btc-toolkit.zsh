#compdef btc-toolkit
# zsh completion for btc-toolkit — static, no dependencies.
# Install: copy into a directory on your $fpath as _btc-toolkit, e.g.
#   mkdir -p ~/.zsh/completions && cp btc-toolkit.zsh ~/.zsh/completions/_btc-toolkit
# and add to ~/.zshrc, then restart zsh:  fpath=(~/.zsh/completions $fpath); autoload -Uz compinit && compinit
_btc_toolkit() {
    local -a commands common operand
    commands=(
        'opreturn:Decode OP_RETURN messages from a transaction'
        'tx:Full transaction details'
        'address:Aggregated address overview'
        'balance:Confirmed + unconfirmed balance'
        'fees:Recommended fee rates + mempool backlog'
        'block:Block metadata by height, hash, or latest'
        'utxo:Unspent outputs of an address'
        'validate:Check an address offline (checksum, network, type)'
        'inscription:Ordinals inscription envelopes in a transaction'
        'decode:Decode a raw transaction offline'
        'verify:Check a transaction is in a block (Merkle proof + work)'
    )
    local -a options
    options=('-h:Show help' '--help:Show help' '-v:Show version' '--version:Show version')
    if (( CURRENT == 2 )); then
        _describe 'command' commands
        _describe 'option' options
        return
    fi
    # Each command gets exactly the flags it accepts.
    common=(
        '--json[Output as JSON]'
        '(-n --network)'{-n,--network}'[Bitcoin network]:network:(mainnet testnet signet)'
        '--api-url[Custom Mempool instance API root]:url:'
        '--timeout[Per-request timeout in seconds]:seconds:'
        '(-h --help)'{-h,--help}'[Show help]'
    )
    # The txid, address, block or raw transaction: free text, but declared so options after it still complete.
    operand=('1::argument:()')
    # Hand _arguments the words from the subcommand on, so it sees "tx --inputs", not "btc-toolkit tx --inputs".
    shift words
    (( CURRENT-- ))
    case $words[1] in
        fees)
            _arguments $common ;;
        opreturn)
            _arguments $common $operand \
                '--file[Read items from file, one per line]:file:_files' \
                '--raw[Show raw hex only, one per line]' ;;
        utxo)
            _arguments $common $operand \
                '--file[Read items from file, one per line]:file:_files' \
                '--confirmed-only[Exclude unconfirmed (mempool) UTXOs]' \
                '--limit[Max UTXOs to display (default 15)]:count:' ;;
        tx)
            _arguments $common $operand \
                '--file[Read items from file, one per line]:file:_files' \
                '--inputs[List each input]' \
                '--outputs[List each output and whether it is spent]' ;;
        decode)
            _arguments $common $operand \
                '--txid[Fetch the raw transaction of this txid]:txid:' ;;
        *)
            _arguments $common $operand \
                '--file[Read items from file, one per line]:file:_files' ;;
    esac
}
_btc_toolkit "$@"
