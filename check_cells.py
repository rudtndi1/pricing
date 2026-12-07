import openpyxl

FILE = r'C:\Users\User\Documents\센터원\2-2자입출차기록 데이터.xlsx'
wb = openpyxl.load_workbook(FILE, data_only=True)

# 정상인 시트 vs 0으로 나온 시트 비교
check_sheets = ['2023년09월', '2023년10월', '2023년11월']

for name in check_sheets:
    ws = wb[name]
    print(f'--- {name} ---')
    for row in ws.iter_rows(min_row=1, max_row=4, values_only=True):
        print(row)
    print()