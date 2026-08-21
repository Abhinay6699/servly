import os
import glob
import re

extensions = ['*.html', '*.js', '*.py', '*.bat', '*.md']
files = []
for ext in extensions:
    files.extend(glob.glob(f'frontend/{ext}'))
    files.extend(glob.glob(f'backend/{ext}'))
    files.extend(glob.glob(ext))

for file in files:
    if os.path.isfile(file):
        with open(file, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Replace Servly with Servly
        new_content = content.replace('Servly', 'Servly')
        
        if new_content != content:
            with open(file, 'w', encoding='utf-8') as f:
                f.write(new_content)
            print(f"Updated {file}")

print("Replacement complete.")
