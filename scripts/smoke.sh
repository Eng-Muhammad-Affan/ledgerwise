#!/bin/bash
# Smoke test of the HCM Lite backend flow (uses wizard admin; DB wiped before & after by caller)
API=${API:-http://localhost:8000/api}
J='-H Content-Type:application/json'
c() { curl -s "$@"; echo; }
tok() { python3 -c "import sys,json;print(json.load(sys.stdin)['token'])"; }
c -X POST $API/setup $J -d '{"company_name":"Acme","email":"admin@acmehr.com","password":"Admin12345"}'
AT=$(curl -s -X POST $API/auth/login $J -d '{"email":"admin@acmehr.com","password":"Admin12345"}' | tok)
echo "blocked:"; c $API/settings -H "Authorization: Bearer $AT"
c -X POST $API/auth/change-password $J -H "Authorization: Bearer $AT" -d '{"current_password":"Admin12345","new_password":"Admin54321"}'
A="-H Authorization:Bearer_$AT"
H() { curl -s -H "Authorization: Bearer $1" "${@:2}"; echo; }
DEPT=$(H $AT -X POST $API/departments $J -d '{"name":"Engineering"}' | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")
H $AT -X POST $API/designations $J -d '{"name":"Engineer"}' >/dev/null
HR=$(H $AT -X POST $API/users $J -d '{"email":"hr@acmehr.com","name":"Hina HR"}')
echo "$HR"
HRPW=$(echo "$HR" | python3 -c "import sys,json;print(json.load(sys.stdin)['temp_password'])")
HT=$(curl -s -X POST $API/auth/login $J -d "{\"email\":\"hr@acmehr.com\",\"password\":\"$HRPW\"}" | tok)
H $HT -X POST $API/auth/change-password $J -d "{\"current_password\":\"$HRPW\",\"new_password\":\"HrPass1234\"}"
EMP=$(H $HT -X POST $API/employees $J -d "{\"first_name\":\"Ali\",\"last_name\":\"Khan\",\"email\":\"ali@acmehr.com\",\"department_id\":\"$DEPT\",\"join_date\":\"2026-01-05\",\"basic_salary\":100000,\"gender\":\"Male\"}")
echo "$EMP" | head -c 300; echo
EPW=$(echo "$EMP" | python3 -c "import sys,json;print(json.load(sys.stdin)['temp_password'])")
ET=$(curl -s -X POST $API/auth/login $J -d "{\"email\":\"ali@acmehr.com\",\"password\":\"$EPW\"}" | tok)
H $ET -X POST $API/auth/change-password $J -d "{\"current_password\":\"$EPW\",\"new_password\":\"AliPass1234\"}"
echo "checkin:"; H $ET -X POST $API/attendance/check-in | head -c 200; echo
echo "dup checkin:"; H $ET -X POST $API/attendance/check-in
H $ET -X POST $API/attendance/check-out | head -c 100; echo
echo "dup checkout:"; H $ET -X POST $API/attendance/check-out
LT=$(H $ET $API/leave/balance | python3 -c "import sys,json;print([b['leave_type_id'] for b in json.load(sys.stdin) if b['type']=='Casual'][0])")
LV=$(H $ET -X POST $API/leave $J -d "{\"leave_type_id\":\"$LT\",\"start_date\":\"2026-12-30\",\"end_date\":\"2027-01-04\",\"reason\":\"trip\"}")
echo "$LV" | head -c 400; echo
LID=$(echo "$LV" | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")
echo "overlap:"; H $ET -X POST $API/leave $J -d "{\"leave_type_id\":\"$LT\",\"start_date\":\"2026-12-31\",\"end_date\":\"2026-12-31\",\"reason\":\"x\"}"
echo "over balance:"; H $ET -X POST $API/leave $J -d "{\"leave_type_id\":\"$LT\",\"start_date\":\"2026-08-03\",\"end_date\":\"2026-08-31\",\"reason\":\"x\"}"
H $HT -X PATCH $API/leave/$LID/decision $J -d '{"decision":"APPROVED","comment":"ok"}'
echo "balance:"; H $ET $API/leave/balance
echo "emp forbidden:"; H $ET $API/users; H $ET "$API/employees" | head -c 200; echo
echo "hr analytics:"; H $HT "$API/analytics/hr" | head -c 600; echo
RUN=$(H $HT -X POST $API/payroll/runs $J -d '{"month":"2026-05"}')
echo "$RUN" | head -c 400; echo
RID=$(echo "$RUN" | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])")
echo "hr finalize forbidden:"; H $HT -X POST $API/payroll/runs/$RID/finalize
H $AT -X POST $API/payroll/runs/$RID/finalize
echo "recompute locked:"; H $HT -X POST $API/payroll/runs/$RID/recompute
H $ET $API/payroll/payslips | head -c 500; echo
PID=$(H $ET $API/payroll/payslips | python3 -c "import sys,json;print(json.load(sys.stdin)[0]['id'])")
curl -s -o /tmp/p.pdf -w "pdf %{http_code} %{size_download}\n" -H "Authorization: Bearer $ET" $API/payroll/payslips/$PID/pdf
H $ET $API/notifications | head -c 300; echo
H $AT "$API/analytics/admin" | head -c 400; echo
H $AT "$API/audit-logs?page_size=3" | grep -c "password_hash" 
printf 'first_name,last_name,email,department,join_date,basic_salary\nSara,Ahmed,sara@acmehr.com,Engineering,2026-02-01,80000\nBad,Row,notanemail,Nope,2026-13-01,-5\n' > /tmp/i.csv
H $HT -X POST "$API/employees/import?dryRun=true" -F file=@/tmp/i.csv
