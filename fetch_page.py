name: Termin-Check

on:
  workflow_dispatch:
  schedule:
    - cron: "*/10 * * * *"

concurrency:
  group: termin-check
  cancel-in-progress: false

jobs:
  check:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Abhängigkeiten installieren
        run: pip install -r requirements.txt

      - name: NordVPN verbinden
        env:
          VPN_CONFIG: ${{ secrets.VPN_CONFIG }}
          VPN_USER: ${{ secrets.VPN_USER }}
          VPN_PASS: ${{ secrets.VPN_PASS }}
        run: |
          sudo apt-get update -qq
          sudo apt-get install -y -qq openvpn
          echo "$VPN_CONFIG" | base64 -d > /tmp/nord.ovpn
          echo "$VPN_USER" > /tmp/auth.txt
          echo "$VPN_PASS" >> /tmp/auth.txt
          sudo openvpn --config /tmp/nord.ovpn --auth-user-pass /tmp/auth.txt --daemon --log /tmp/vpn.log
          for i in $(seq 1 30); do
            if grep -q "Initialization Sequence Completed" /tmp/vpn.log 2>/dev/null; then
              echo "VPN verbunden"; break
            fi
            sleep 1
          done
          if ! grep -q "Initialization Sequence Completed" /tmp/vpn.log 2>/dev/null; then
            echo "VPN-Verbindung fehlgeschlagen:"; sudo tail -n 30 /tmp/vpn.log; exit 1
          fi
          curl -s https://ipinfo.io/ip

      - name: Seite abrufen
        id: fetch
        continue-on-error: true
        run: python fetch_page.py

      - name: Chromium installieren
        if: steps.fetch.outcome == 'failure'
        run: python -m playwright install --with-deps chromium

      - name: Fallback
        if: steps.fetch.outcome == 'failure'
        env:
          STATE_JSON: ${{ secrets.STATE_JSON }}
        run: |
          if [ -n "$STATE_JSON" ]; then
            echo "$STATE_JSON" | base64 -d > state.json
          fi
          python fallback.py

      - name: Notify
        if: success()
        env:
          NOTIFY_URL: ${{ secrets.NOTIFY_URL }}
        run: |
          if [ -n "$NOTIFY_URL" ]; then
            curl --fail-with-body -X POST -H "Content-Type: text/plain" --data "Treffer" "$NOTIFY_URL"
          else
            echo "Kein NOTIFY_URL gesetzt"
          fi
