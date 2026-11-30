import random
import subprocess
import time
from datetime import datetime

INTERVAL_SECONDS = 300

SCENARIOS = {
    "worker-crash": ["kill", "re2:worker"],
    "redis-down": ["kill", "re2:redis-1"],
    "postgres-freeze": ["pause", "--duration", "60s", "re2:postgres"],
}

while True:
    started = time.time()
    name = random.choice(list(SCENARIOS))
    timestamp = datetime.now().isoformat(timespec="seconds")

    print(f"{timestamp} {name}", flush=True)
    with open("chaos.log", "a") as log:
        log.write(f"{timestamp} {name}\n")

    subprocess.run(["docker", "compose", "--profile", "chaos", "run", "--rm", "pumba", *SCENARIOS[name]])

    time.sleep(max(0, INTERVAL_SECONDS - (time.time() - started)))
