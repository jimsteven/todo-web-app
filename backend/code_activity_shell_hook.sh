#!/bin/bash
# Code Activity Shell Hook
# Add this to your ~/.zshrc or ~/.bashrc to track terminal activity
#
# Usage: source /path/to/code_activity_shell_hook.sh

CODE_ACTIVITY_URL="http://127.0.0.1:8765/heartbeat"

# Function to send heartbeat (silent, non-blocking)
# Only sends heartbeats from interactive user shells (not from Amp/scripts)
_code_activity_heartbeat() {
    # Skip if CODE_ACTIVITY_SKIP is set (used by Amp)
    [[ -n "$CODE_ACTIVITY_SKIP" ]] && return
    
    # Skip if running inside Amp
    [[ -n "$AMP_THREAD_ID" ]] && return
    [[ -n "$AMP_SESSION_ID" ]] && return
    
    # Skip if TERM_PROGRAM suggests non-interactive or Amp-related
    case "$TERM_PROGRAM" in
        *amp*|*Amp*) return ;;
    esac
    
    # Skip if parent process is python/node (likely Amp or a script)
    local parent_cmd=$(ps -o comm= -p $PPID 2>/dev/null)
    case "$parent_cmd" in
        python*|Python*|node*|amp*) return ;;
    esac
    
    # Check grandparent too (Amp -> bash -> this shell)
    local grandparent_pid=$(ps -o ppid= -p $PPID 2>/dev/null | tr -d ' ')
    if [[ -n "$grandparent_pid" ]]; then
        local grandparent_cmd=$(ps -o comm= -p $grandparent_pid 2>/dev/null)
        case "$grandparent_cmd" in
            python*|Python*|node*|amp*) return ;;
        esac
    fi
    
    (curl -s -X POST "$CODE_ACTIVITY_URL" -o /dev/null 2>/dev/null &) 2>/dev/null
}

# Detect shell type and set up hooks
if [[ -n "$ZSH_VERSION" ]]; then
    # ZSH: Use preexec (before command) and precmd (after command)
    autoload -Uz add-zsh-hook
    
    _code_activity_preexec() {
        _code_activity_heartbeat
    }
    
    _code_activity_precmd() {
        _code_activity_heartbeat
    }
    
    add-zsh-hook preexec _code_activity_preexec
    add-zsh-hook precmd _code_activity_precmd
    
elif [[ -n "$BASH_VERSION" ]]; then
    # BASH: Use PROMPT_COMMAND and DEBUG trap
    _code_activity_prompt_command() {
        _code_activity_heartbeat
    }
    
    # Append to PROMPT_COMMAND
    if [[ -z "$PROMPT_COMMAND" ]]; then
        PROMPT_COMMAND="_code_activity_prompt_command"
    else
        PROMPT_COMMAND="_code_activity_prompt_command; $PROMPT_COMMAND"
    fi
    
    # Also trigger on command execution (DEBUG trap)
    trap '_code_activity_heartbeat' DEBUG
fi

echo "✓ Code activity tracking enabled"
