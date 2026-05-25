{
  description = "Стенд для сбора сырых несжатых блоков MongoDB (WiredTiger)";

  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs/nixos-unstable";
  };

  outputs = { self, nixpkgs }:
    let
      system = "x86_64-linux"; # Измените на aarch64-linux / x86_64-darwin при необходимости
      pkgs = import nixpkgs { inherit system; };
      
      pythonEnv = pkgs.python3.withPackages (ps: [
        ps.pymongo # Официальный драйвер для работы с MongoDB
      ]);
    in
    {
      devShells.${system}.default = pkgs.mkShell {
        buildInputs = [
          pkgs.cargo
          pkgs.rustc
          pkgs.mongodb
          pythonEnv
        ];

        shellHook = ''
          export MG_DIR="$PWD/mongo_data"
          export MG_CONF="$MG_DIR/mongod.conf"
          export MG_LOG="$MG_DIR/mongod.log"
          export PORT=27017
          
          mkdir -p "$MG_DIR"

           # Генерируем конфигурацию mongod.conf
          if [ ! -f "$MG_CONF" ]; then
            echo "[Nix] Создание локальной конфигурации MongoDB..."
            cat <<EOF > "$MG_CONF"
storage:
  dbPath: "$MG_DIR"
  wiredTiger:
    engineConfig:
      cacheSizeGB: 0.25 # Минимальный кэш для быстрой синхронизации с диском
    collectionConfig:
      # КРИТИЧНО: Отключаем встроенное сжатие блоков (Snappy/ZSTD) для коллекций
      blockCompressor: none
    indexConfig:
      # Отключаем сжатие префиксов для индексов
      prefixCompression: false
systemLog:
  destination: file
  path: "$MG_LOG"
  logAppend: true
net:
  bindIp: 127.0.0.1
  port: $PORT
processManagement:
  fork: true # Запуск в режиме демона
EOF
          fi

          echo "--------------------------------------------------------"
          echo " Доступные команды MongoDB-стенда:"
          echo "   start-mongo - Запустить локальный сервер MongoDB"
          echo "   stop-mongo  - Остановить сервер MongoDB"
          echo "   run-bench   - Сгенерировать данные и собрать блоки (.wt)"
          echo "   run-entropy - Вычислить энтропию"
          echo "--------------------------------------------------------"

          alias start-mongo="mongod --config \$MG_CONF"
          alias stop-mongo="mongod --config \$MG_CONF --shutdown"
          alias run-bench="python collect_mongo_blocks.py"
          alias run-entropy="cargo run --release --manifest-path=$PWD/entropy_analyzer/Cargo.toml --"
        '';
      };
    };
}
