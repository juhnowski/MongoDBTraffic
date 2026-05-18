# Этот скрипт создает базу данных mongo_bench, поочередно заполняет коллекции тестовыми сценариями, 
# а затем с помощью специальной команды fsync фиксирует все данные на диск. 
# После этого СУБД безопасно останавливается для копирования файлов коллекций WiredTiger (.wt).
import os
import shutil
import time
import subprocess
from pymongo import MongoClient

OUTPUT_DIR = "./mongo_bench_blocks"
MG_DATA_DIR = "./mongo_data"

SCENARIOS = {
    "1_duplicates": {
        "coll": "test_duplicates",
        "data_gen": lambda: [
            {"payload": "КОНСТАНТНЫЙ_ТЕКСТ_ДЛЯ_ПРОВЕРКИ_ДЕДУПЛИКАЦИИ_ВАРИАНТ_М_М_М_М_М_М" if i % 2 == 0 
                        else "ДРУГОЙ_ШАБЛОННЫЙ_БЛОК_ДАННЫХ_МИН_МАКС_М_М_М_М_М_М_М_М_М"}
            for i in range(40000)
        ]
    },
    "2_updates": {
        "coll": "test_updates",
        "data_gen": lambda: [{"_id": i, "counter": 0, "status": "init"} for i in range(15000)],
        "post_op": lambda db: [
            db.test_updates.update_many({"_id": {"$mod": [2, 0]}}, {"$inc": {"counter": 1}, "$set": {"status": "updated"}}),
            db.test_updates.update_many({"_id": {"$mod": [3, 0]}}, {"$inc": {"counter": 5}, "$set": {"status": "modified"}})
        ]
    },
    "3_denormalized": {
        "coll": "test_denormalized",
        "data_gen": lambda: [
            {
                "region": ["Москва", "СПб", "Сибирь"][i % 3],
                "manager": ["Иванов И.И.", "Петров П.П."][i % 2],
                "info": {"segment": "B2B", "priority": "high", "nested_padding": "X" * 100}
            }
            for i in range(25000)
        ]
    },
    "4_binary": {
        "coll": "test_binary",
        "data_gen": lambda: [{"file_id": i, "raw_bytes": os.urandom(8000)} for i in range(1000)]
    }
}

def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    client = MongoClient("mongodb://127.0.0.1:27017/")
    db = client.mongo_bench
    
    # Словарь для связи имени сценария и внутреннего URI коллекции WiredTiger
    collection_uris = {}
    
    for name, config in SCENARIOS.items():
        print(f"\n--- Сценарий MongoDB: {name} ---")
        coll_name = config["coll"]
        
        db[coll_name].drop()
        
        print(f"    Вставка документов в формате BSON...")
        docs = config["data_gen"]()
        db[coll_name].insert_many(docs)
        
        if "post_op" in config:
            print(f"    Модификация документов (эффект фрагментации в WiredTiger)...")
            config["post_op"](db)
            
        # Узнаем системное имя файла коллекции на диске через stats()
        stats = db.command("collStats", coll_name)
        # URI выглядит как 'statistics:table:collection-7-4340578613437175861'
        # Нам нужно имя файла: 'collection-7-4340578613437175861.wt'
        uri = stats["wiredTiger"]["uri"].split("table:")[1]
        collection_uris[name] = f"{uri}.wt"

    # Принудительно сбрасываем все грязные страницы WiredTiger из памяти на диск
    print("\n[+] Выполнение команды FSYNC (сброс кэша WiredTiger)...")
    db.command("fsync", lock=False)
    client.close()
    
    # Безопасно тушим MongoDB перед копированием, чтобы файлы не изменились
    print("[+] Останавливаем MongoDB для фиксации файлов...")
    subprocess.run("mongod --config ./mongo_data/mongod.conf --shutdown", shell=True)
    time.sleep(2)
    
    print("\n[+] Сбор файлов коллекций .wt для алгоритма дедупликации...")
    for name, filename in collection_uris.items():
        src_file = os.path.join(MG_DATA_DIR, filename)
        dest_file = os.path.join(OUTPUT_DIR, f"mongodb_{name}.wt.raw")
        
        if os.path.exists(src_file):
            shutil.copy(src_file, dest_file)
            size_kb = os.path.getsize(dest_file) // 1024
            print(f"    Сохранено: {dest_file} ({size_kb} KB)")
        else:
            print(f"    Ошибка: Файл {filename} не найден!")
            
    # Запускаем MongoDB обратно
    print("\n[+] Перезапуск MongoDB сервера...")
    subprocess.run("mongod --config ./mongo_data/mongod.conf", shell=True)
    print("[+] Готово!")

if __name__ == "__main__":
    main()
