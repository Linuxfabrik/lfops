#!/usr/bin/env bash
# Generates a throwaway test PKI into the directory given as $1:
# * ca1 and ca2: two independent CAs, as with several issuing CAs
# * server: the RADIUS server certificate, issued by ca1
# * client certificates, each with a different name in CN and SAN DNS:
#   allowed (ca1), spaces (ca1, a CN with spaces), notlisted (ca1, not on the allowlist), revoked (ca1, in the
#   CRL of ca1) and fromca2 (issued by ca2)
# * ca1.crl.der and ca2.crl.der
# * forged.crl.der: a CRL with the issuer name of ca1, signed with another key

set -o errexit -o nounset

dir="$1"
mkdir --parents "$dir"
cd "$dir"

new_ca() {
    local ca="$1"
    mkdir --parents "$ca-db"
    : > "$ca-db/index.txt"
    echo '01' > "$ca-db/crlnumber"
    openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days 3650 \
        -subj "/CN=Molecule Test ${ca^^}" \
        -keyout "$ca.key" -out "$ca.pem" 2> /dev/null
    printf '%s\n' \
        '[ca]' 'default_ca = test' \
        '[test]' "database = $ca-db/index.txt" "crlnumber = $ca-db/crlnumber" \
        'default_md = sha256' 'default_crl_days = 3650' > "$ca.cnf"
}

# usage: new_cert <ca> <name> <CN> <SAN DNS> <extendedKeyUsage>
new_cert() {
    local ca="$1" name="$2" cn="$3" san="$4" eku="$5"
    openssl req -newkey rsa:2048 -nodes -sha256 -subj "/CN=$cn" \
        -keyout "$name.key" -out "$name.csr" 2> /dev/null
    printf '%s\n' "subjectAltName = DNS:$san" "extendedKeyUsage = $eku" > "$name.ext"
    openssl x509 -req -sha256 -days 3650 -in "$name.csr" \
        -CA "$ca.pem" -CAkey "$ca.key" -CAcreateserial \
        -extfile "$name.ext" -out "$name.pem" 2> /dev/null
}

new_ca 'ca1'
new_ca 'ca2'
new_cert 'ca1' 'server' 'radius.example.com' 'radius.example.com' 'serverAuth'
new_cert 'ca1' 'allowed' 'allowed-cn' 'allowed.example.com' 'clientAuth'
new_cert 'ca1' 'spaces' 'John Doe Laptop' 'spaces.example.com' 'clientAuth'
new_cert 'ca1' 'notlisted' 'notlisted-cn' 'notlisted.example.com' 'clientAuth'
new_cert 'ca1' 'revoked' 'revoked-cn' 'revoked.example.com' 'clientAuth'
new_cert 'ca2' 'fromca2' 'fromca2-cn' 'fromca2.example.com' 'clientAuth'

openssl ca -config ca1.cnf -revoke revoked.pem -keyfile ca1.key -cert ca1.pem 2> /dev/null
for ca in ca1 ca2; do
    openssl ca -config "$ca.cnf" -gencrl -keyfile "$ca.key" -cert "$ca.pem" -out "$ca.crl.pem" 2> /dev/null
    openssl crl -in "$ca.crl.pem" -outform DER -out "$ca.crl.der"
done

openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days 3650 -subj '/CN=Molecule Test CA1' \
    -keyout forged.key -out forged.pem 2> /dev/null
openssl ca -config ca1.cnf -gencrl -keyfile forged.key -cert forged.pem -out forged.crl.pem 2> /dev/null
openssl crl -in forged.crl.pem -outform DER -out forged.crl.der
