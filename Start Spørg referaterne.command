#!/bin/bash
# Start Spørg referaterne with a double-click (macOS).
# Does the same as typing in Terminal:  cd <this folder>; source .venv/bin/activate; streamlit run app.py
# First time: if macOS says it can't be opened, right-click the file -> Open -> Open.
# Stop the app: close this Terminal window, or press Ctrl + C in it.

cd "$(dirname "$0")" || exit 1

if [ ! -x ".venv/bin/python" ]; then
    echo "Fandt ikke Python-miljøet (.venv) i denne mappe."
    echo "Følg installationen i KOM-I-GANG.md først."
    read -r -p "Tryk Enter for at lukke." _
    exit 1
fi

# Start Ollama (the local language model) if it isn't running. Without it, the app can still search.
if ! curl -s -o /dev/null http://localhost:11434; then
    if [ -d "/Applications/Ollama.app" ]; then
        echo "Starter Ollama …"
        open -a Ollama
        sleep 3
    else
        echo "Ollama er ikke installeret. Appen kan søge, men ikke skrive svar."
    fi
fi

echo "Starter Spørg referaterne. Browseren åbner om lidt."
echo "Luk dette vindue (eller tryk Ctrl + C) for at stoppe appen."
exec .venv/bin/python -m streamlit run app.py
