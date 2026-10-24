import csv
from collections import Counter

event_types = Counter()
link_samples = []

with open('dataset/system_activity.csv', 'r', encoding='utf-8') as f:
    reader = csv.DictReader(f)
    for row in reader:
        event_types[row['event_type']] += 1
        if 'LINK' in row['event_type'] or 'IDENTITY' in row['event_type'] or 'user_' in row['details']:
            if len(link_samples) < 15:
                link_samples.append(row)

print("Event types:", event_types.most_common())
print("\nSample link rows:")
for s in link_samples:
    print(s)
