with open('dataset/evidence/logs/resource_lookup_trace_20260926_103856.log', 'r', encoding='utf-8') as f:
    lines = [f.readline() for _ in range(50)]
    print(''.join(lines))
