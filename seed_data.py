"""
seed_data.py — Seed the SQLite database with hierarchical support categories.
"""

import sys
import os

# Allow running from project root without installing the package
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "backend"))

from app.database import init_db, SessionLocal
from app.models import Category, RequiredQuestion

# Hierarchical data structure
HIERARCHY = [
    {
        "name": "Teknik Destek",
        "description": "Yazılımsal hatalar ve teknik yardım.",
        "subcategories": [
            {
                "name": "Hata Bildirimi",
                "description": "Beklenmeyen bir hata veya bug bildirin.",
                "questions": [
                    "Hangi işletim sistemini kullanıyorsunuz?", 
                    "Hatanın gerçekleşmesi için izlediğiniz adımları anlatır mısınız?",
                    "Aldığınız hata mesajı nedir?"
                ]
            },
            {
                "name": "Kurulum Sorunları",
                "description": "Uygulama kurulumu ile ilgili yaşadığınız sorunlar.",
                "questions": [
                    "Kurulum sırasında hangi hata kodunu aldınız?",
                    "Daha önce aynı uygulamayı bu bilgisayara kurmuş muydunuz?"
                ]
            }
        ]
    },
    {
        "name": "Hesap İşlemleri",
        "description": "Üyelik ve profil yönetimi.",
        "subcategories": [
            {
                "name": "Şifre Sıfırlama",
                "description": "Giriş yapamıyorum, şifremi unuttum.",
                "questions": [
                    "Kayıtlı e-posta adresiniz nedir?",
                    "Şifre sıfırlama linki e-postanıza ulaştı mı?"
                ]
            },
            {
                "name": "Üyelik İptali",
                "description": "Hesabımı kapatmak istiyorum.",
                "questions": [
                    "Ayrılma nedeninizi kısaca belirtir misiniz?",
                    "Kullanıcı adınız nedir?"
                ]
            }
        ]
    }
]

def seed():
    print("Veritabanı başlatılıyor...")
    init_db()
    db = SessionLocal()

    try:
        for main_cat in HIERARCHY:
            # Check for main category
            db_main = db.query(Category).filter(Category.name == main_cat["name"]).first()
            if not db_main:
                db_main = Category(name=main_cat["name"], description=main_cat["description"])
                db.add(db_main)
                db.flush()
                print(f"  [OK] Ana kategori oluşturuldu: {main_cat['name']}")
            else:
                print(f"  [SKIP] Ana kategori zaten var: {main_cat['name']}")

            for sub_cat in main_cat["subcategories"]:
                db_sub = db.query(Category).filter(Category.name == sub_cat["name"]).first()
                if not db_sub:
                    db_sub = Category(
                        name=sub_cat["name"], 
                        description=sub_cat["description"],
                        parent_id=db_main.id
                    )
                    db.add(db_sub)
                    db.flush()
                    print(f"    [OK] Alt kategori oluşturuldu: {sub_cat['name']}")
                    
                    for i, q in enumerate(sub_cat["questions"]):
                        db.add(RequiredQuestion(
                            category_id=db_sub.id,
                            question_text=q,
                            sort_order=i
                        ))
                else:
                    print(f"    [SKIP] Alt kategori zaten var: {sub_cat['name']}")

        db.commit()
    except Exception as e:
        db.rollback()
        print(f"Hata: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    seed()
