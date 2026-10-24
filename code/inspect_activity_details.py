import csv

with open('dataset/system_activity.csv', 'r', encoding='utf-8') as f:
    reader = csv.DictReader(f)
    for i, row in enumerate(reader):
        print(f"Row {i}: {row}")
        if i >= 10:
            break
