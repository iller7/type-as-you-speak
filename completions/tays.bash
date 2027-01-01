# tays(1) bash completion — opt-in.
#
# Enable it by sourcing this file from your shell startup
# (docs/usage.md documents the route):
#
#     source /path/to/type-as-you-speak/completions/tays.bash
#
# The lists below are static — every subcommand and flag the CLI declares —
# and tests/release/test_shell_completion.py checks them against
# cli.build_parser(), so a new command or flag cannot ship unlisted.

_tays_complete() {
    local cur word subcmd i
    local -a commands flags
    COMPREPLY=()
    cur="${COMP_WORDS[COMP_CWORD]}"

    # The subcommand is the first plain (non-flag) word after "tays".
    subcmd=""
    for ((i = 1; i < COMP_CWORD; i++)); do
        word="${COMP_WORDS[i]}"
        case "$word" in
            -*) ;;
            *) subcmd="$word"; break ;;
        esac
    done

    # Top level: the subcommands and the flags the main parser declares.
    commands=(start stop cancel toggle status logs setup download models use-checkout use-snapshot devices doctor debug bug-report gui monitor pill tray keybind uninstall)
    flags=(--version -h --help)

    # Below a subcommand: exactly the flags that subparser declares.
    case "$subcmd" in
        start) flags=(--model --engine -h --help) ;;
        stop) flags=(--json -h --help) ;;
        cancel) flags=(--json -h --help) ;;
        toggle) flags=(--model --engine --json -h --help) ;;
        status) flags=(--json -h --help) ;;
        logs) flags=(--follow --lines -h --help) ;;
        setup) flags=(--download-model --fix-input --fix-gpu --fix-docs --fix-tools --no-addons -h --help) ;;
        download) flags=(--engine --force --cleanup -h --help) ;;
        models) flags=(--engine -h --help) ;;
        use-checkout) flags=(-h --help) ;;
        use-snapshot) flags=(-h --help) ;;
        devices) flags=(-h --help) ;;
        doctor) flags=(--json -h --help) ;;
        debug) flags=(--decode -h --help) ;;
        bug-report) flags=(--output -h --help) ;;
        gui) flags=(--detach -h --help) ;;
        monitor) flags=(--detach --settings --tab -h --help) ;;
        pill) flags=(--detach -h --help) ;;
        tray) flags=(--detach -h --help) ;;
        keybind) flags=(--de --push-to-talk -h --help) ;;
        uninstall) flags=(-h --help) ;;
    esac

    if [[ "$cur" == -* ]]; then
        mapfile -t COMPREPLY < <(compgen -W "${flags[*]}" -- "$cur")
    elif [[ -z "$subcmd" ]]; then
        mapfile -t COMPREPLY < <(compgen -W "${commands[*]}" -- "$cur")
    fi
}

complete -F _tays_complete tays
