/* Operational OpenSSL-provider check, not a FIPS validation claim.
 * Compile against the same private OpenSSL prefix used by NGINX.
 */
#include <stdio.h>
#include <string.h>

#include <openssl/crypto.h>
#include <openssl/err.h>
#include <openssl/evp.h>
#include <openssl/provider.h>

int
main(void)
{
    static const unsigned char expected_sha256[32] = {
        0xba, 0x78, 0x16, 0xbf, 0x8f, 0x01, 0xcf, 0xea,
        0x41, 0x41, 0x40, 0xde, 0x5d, 0xae, 0x22, 0x23,
        0xb0, 0x03, 0x61, 0xa3, 0x96, 0x17, 0x7a, 0x9c,
        0xb4, 0x10, 0xff, 0x61, 0xf2, 0x00, 0x15, 0xad
    };
    EVP_MD *sha256 = NULL, *md5 = NULL;
    EVP_MD_CTX *ctx = NULL;
    const OSSL_PROVIDER *provider;
    unsigned char digest[EVP_MAX_MD_SIZE];
    unsigned int digest_length = 0;
    int status = 1;

    printf("Library: %s\n", OpenSSL_version(OPENSSL_VERSION));
    printf("Config: %s\n", OpenSSL_version(OPENSSL_DIR));

    if (!OPENSSL_init_crypto(OPENSSL_INIT_LOAD_CONFIG, NULL)) {
        fprintf(stderr, "FAIL: OpenSSL configuration could not be loaded\n");
        goto done;
    }
    if (!EVP_default_properties_is_fips_enabled(NULL)) {
        fprintf(stderr, "FAIL: application default properties do not require fips=yes\n");
        goto done;
    }
    if (!OSSL_PROVIDER_available(NULL, "fips")
        || !OSSL_PROVIDER_available(NULL, "base")) {
        fprintf(stderr, "FAIL: fips and base providers must already be active\n");
        goto done;
    }

    /* No explicit property/provider argument: exercise application defaults. */
    sha256 = EVP_MD_fetch(NULL, "SHA256", NULL);
    if (sha256 == NULL) {
        fprintf(stderr, "FAIL: default SHA-256 fetch failed\n");
        goto done;
    }
    provider = EVP_MD_get0_provider(sha256);
    if (provider == NULL
        || strcmp(OSSL_PROVIDER_get0_name(provider), "fips") != 0) {
        fprintf(stderr, "FAIL: default SHA-256 was not fetched from provider fips\n");
        goto done;
    }
    ctx = EVP_MD_CTX_new();
    if (ctx == NULL
        || !EVP_DigestInit_ex(ctx, sha256, NULL)
        || !EVP_DigestUpdate(ctx, "abc", 3)
        || !EVP_DigestFinal_ex(ctx, digest, &digest_length)
        || digest_length != sizeof(expected_sha256)
        || CRYPTO_memcmp(digest, expected_sha256, sizeof(expected_sha256)) != 0) {
        fprintf(stderr, "FAIL: FIPS-provider SHA-256 known-answer operation failed\n");
        goto done;
    }
    printf("PASS: default fips=yes; active fips/base; SHA-256 provider=fips and known answer correct\n");

    md5 = EVP_MD_fetch(NULL, "MD5", NULL);
    if (md5 != NULL) {
        fprintf(stderr, "FAIL: default MD5 fetch unexpectedly succeeded\n");
        goto done;
    }
    ERR_clear_error(); /* Failure of this disallowed fetch is expected. */
    printf("PASS: default MD5 fetch rejected\n");
    status = 0;

done:
    if (status != 0)
        ERR_print_errors_fp(stderr);
    EVP_MD_free(md5);
    EVP_MD_CTX_free(ctx);
    EVP_MD_free(sha256);
    return status;
}
