import unittest

import pymupdf

from app.pdf_tools.pdf_unlock import InvalidPdfError, PdfPasswordRequiredError, unlock_pdf


def build_pdf(**save_options) -> bytes:
    document = pymupdf.open()
    for index in range(2):
        document.new_page().insert_text((72, 100), f"HOJA {index + 1}", fontsize=20)
    return document.tobytes(**save_options)


def page_texts(pdf_bytes: bytes) -> list[str]:
    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as document:
        return [page.get_text().strip() for page in document]


class UnlockPdfTest(unittest.TestCase):
    def test_debe_quitar_el_cifrado_de_un_pdf_con_clave_de_propietario(self):
        protected = build_pdf(
            encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="", permissions=pymupdf.PDF_PERM_PRINT
        )

        unlocked, changed = unlock_pdf(protected)

        self.assertTrue(changed)
        with pymupdf.open(stream=unlocked, filetype="pdf") as document:
            self.assertFalse((document.metadata or {}).get("encryption"))
        self.assertEqual(page_texts(unlocked), ["HOJA 1", "HOJA 2"])

    def test_debe_devolver_sin_cambios_un_pdf_sin_proteccion(self):
        plain = build_pdf()

        unlocked, changed = unlock_pdf(plain)

        self.assertFalse(changed)
        self.assertIs(unlocked, plain)

    def test_debe_rechazar_un_pdf_con_clave_de_apertura(self):
        locked = build_pdf(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="secreta")

        with self.assertRaises(PdfPasswordRequiredError):
            unlock_pdf(locked)

    def test_debe_rechazar_un_archivo_que_no_es_pdf(self):
        with self.assertRaises(InvalidPdfError):
            unlock_pdf(b"esto no es un pdf")


if __name__ == "__main__":
    unittest.main()
