import csv
import glob

for path in glob.glob('dataset/*.csv'):
    with open(path, 'r', encoding='utf-8') as f:
        reader = csv.reader(f)
        header = next(reader)
        print(f"{path}: {header}")
