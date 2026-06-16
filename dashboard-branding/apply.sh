#!/bin/bash
# Apply InfinityBio branding overlay onto /opt/saleor-dashboard before build.
# Idempotent — safe to re-run. Leaves upstream source clean for git pull.
set -e
OVERLAY=/opt/saleor/dashboard-branding/overlay
DASH=/opt/saleor-dashboard

echo "→ Logos to assets/images/ (login + sidebar)"
cp -v "$OVERLAY"/assets/images/*.svg "$DASH/assets/images/"
cp -v "$OVERLAY"/assets/images/*.png "$DASH/assets/images/"

echo "→ Favicons to public/ (Vite's static-copy dir)"
mkdir -p "$DASH/public"
cp -v "$OVERLAY"/assets/favicons/* "$DASH/public/"

echo "→ Patch index.html title + description"
sed -i 's|Sign in to the Saleor Dashboard|Sign in to InfinityBio Labs|g' "$DASH/src/index.html"
sed -i 's|Sign in to InfinityBio Labs to manage your orders, payments, products and more.|Manage InfinityBio Labs orders, products, and operations.|g' "$DASH/src/index.html"

echo "→ Patch sidebar branding text (MountingPoint.tsx)"
sed -i 's|Saleor Dashboard|InfinityBio Labs|g' "$DASH/src/components/Sidebar/MountingPoint.tsx"

echo "→ Add favicon link tags to index.html if missing"
if ! grep -q "favicon.ico" "$DASH/src/index.html"; then
    python3 -c "
path = '$DASH/src/index.html'
links = '<link rel=\"icon\" type=\"image/x-icon\" href=\"/dashboard/favicon.ico\" />\n    <link rel=\"icon\" type=\"image/png\" sizes=\"32x32\" href=\"/dashboard/favicon-32x32.png\" />\n    <link rel=\"icon\" type=\"image/png\" sizes=\"16x16\" href=\"/dashboard/favicon-16x16.png\" />\n    <link rel=\"apple-touch-icon\" sizes=\"180x180\" href=\"/dashboard/apple-touch-icon.png\" />\n    '
with open(path) as f: html = f.read()
html = html.replace('</head>', links + '</head>')
with open(path, 'w') as f: f.write(html)
"
fi

echo "→ Patch Dockerfile to COPY public/ (Vite static-copy dir) if missing"
if ! grep -q "^COPY public/ public/" "$DASH/Dockerfile"; then
    sed -i '/^COPY src\/ src\//a COPY public/ public/' "$DASH/Dockerfile"
fi

echo "Done. Now build:"
echo "  cd $DASH && docker build --build-arg API_URL=https://api.infinitybiolabs.com/graphql/ -t infinitybio-dashboard:latest ."
