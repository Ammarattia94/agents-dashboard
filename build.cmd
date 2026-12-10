@echo off
rem Builds "Agents Dashboard.exe" and puts it on the Desktop.
python -m PyInstaller --noconfirm --onefile --noconsole --name "Agents Dashboard" --icon icon.ico --add-data "dashboard.html;." --collect-data tzdata --distpath dist --workpath build dashboard.py
for /f "delims=" %%d in ('powershell -NoProfile -Command "[Environment]::GetFolderPath('Desktop')"') do copy /y "dist\Agents Dashboard.exe" "%%d\"
