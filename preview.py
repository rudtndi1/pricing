import openpyxl

wb = openpyxl.load_workbook(r'C:\Users\User\Documents\센터원\2-2자입출차기록 데이터.xlsx', data_only=True)
print("시트 목록:", wb.sheetnames)
print()
for name in wb.sheetnames[:3]:
    ws = wb[name]
    print(f'--- {name} (총 {ws.max_row}행 x {ws.max_column}열) ---')
    for row in ws.iter_rows(min_row=1, max_row=5, values_only=True):
        print(row)
    print()