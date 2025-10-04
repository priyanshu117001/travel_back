from fastapi import APIRouter, HTTPException, Depends
from ..schemas import ExpenseCreate, ExpenseOut, BudgetSummary, BalanceItem, Settlement
from .. import db
from bson import ObjectId
from datetime import datetime
from typing import List
from app.routers.auth import get_current_user, UserOut

router = APIRouter(prefix="/trips", tags=["Expenses & Budget"])


# -------------------------
# Helpers
# -------------------------
async def get_trip_or_404(trip_id: str):
    try:
        oid = ObjectId(trip_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid trip id")
    trip = await db.trips_collection.find_one({"_id": oid})
    if not trip:
        raise HTTPException(status_code=404, detail="Trip not found")
    return trip


def is_trip_member(user: UserOut, trip):
    return ObjectId(user.id) in trip.get("members", [])


def is_trip_admin(user: UserOut, trip):
    return str(trip["created_by"]) == str(user.id)


# -------------------------
# Endpoints
# -------------------------

# 1. Add Expense
@router.post("/{trip_id}/expenses", response_model=ExpenseOut)
async def add_expense(
    trip_id: str,
    payload: ExpenseCreate,
    current_user: UserOut = Depends(get_current_user)
):
    trip = await get_trip_or_404(trip_id)
    if not is_trip_member(current_user, trip):
        raise HTTPException(status_code=403, detail="Not a member of trip")

    shared_with = (
        [ObjectId(uid) for uid in payload.shared_with]
        if payload.shared_with else trip.get("members", [])
    )

    doc = {
        "trip_id": ObjectId(trip_id),
        "title": payload.title,
        "amount": payload.amount,
        "paid_by": ObjectId(payload.paid_by),
        "shared_with": shared_with,
        "created_at": datetime.utcnow(),
    }
    res = await db.expenses_collection.insert_one(doc)

    return ExpenseOut(
        id=str(res.inserted_id),
        trip_id=trip_id,
        title=payload.title,
        amount=payload.amount,
        paid_by=payload.paid_by,
        shared_with=[str(uid) for uid in shared_with],
        created_at=doc["created_at"]
    )


# 2. List Expenses
@router.get("/{trip_id}/expenses", response_model=List[ExpenseOut])
async def list_expenses(trip_id: str, current_user: UserOut = Depends(get_current_user)):
    trip = await get_trip_or_404(trip_id)
    if not is_trip_member(current_user, trip):
        raise HTTPException(status_code=403, detail="Not a member of trip")

    cursor = db.expenses_collection.find({"trip_id": ObjectId(trip_id)})
    expenses = []
    async for e in cursor:
        expenses.append(
            ExpenseOut(
                id=str(e["_id"]),
                trip_id=str(e["trip_id"]),
                title=e["title"],
                amount=e["amount"],
                paid_by=str(e["paid_by"]),
                shared_with=[str(uid) for uid in e["shared_with"]],
                created_at=e["created_at"],
            )
        )
    return expenses


# 3. Delete Expense
@router.delete("/{trip_id}/expenses/{expense_id}")
async def delete_expense(
    trip_id: str,
    expense_id: str,
    current_user: UserOut = Depends(get_current_user)
):
    trip = await get_trip_or_404(trip_id)
    if not is_trip_member(current_user, trip):
        raise HTTPException(status_code=403, detail="Not a member of trip")

    try:
        oid = ObjectId(expense_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid expense id")

    expense = await db.expenses_collection.find_one({"_id": oid})
    if not expense:
        raise HTTPException(status_code=404, detail="Expense not found")

    if str(expense["paid_by"]) != current_user.id and not is_trip_admin(current_user, trip):
        raise HTTPException(status_code=403, detail="Not allowed to delete")

    await db.expenses_collection.delete_one({"_id": oid})
    return {"detail": "Expense deleted"}


# 4. Budget Summary
@router.get("/{trip_id}/budget/summary", response_model=BudgetSummary)
async def budget_summary(trip_id: str, current_user: UserOut = Depends(get_current_user)):
    trip = await get_trip_or_404(trip_id)
    if not is_trip_member(current_user, trip):
        raise HTTPException(status_code=403, detail="Not a member of trip")

    cursor = db.expenses_collection.find({"trip_id": ObjectId(trip_id)})
    expenses = []
    async for e in cursor:
        expenses.append(e)

    balances = {}
    members = [str(uid) for uid in trip.get("members", [])]
    for m in members:
        balances[m] = {"paid": 0.0, "owed": 0.0}

    for e in expenses:
        paid_by = str(e["paid_by"])
        amount = e["amount"]
        shared_with = [str(uid) for uid in e["shared_with"]]
        split_amount = amount / len(shared_with)

        balances[paid_by]["paid"] += amount
        for uid in shared_with:
            balances[uid]["owed"] += split_amount

    balance_items = []
    creditors, debtors = [], []
    for uid, val in balances.items():
        net = val["paid"] - val["owed"]
        balance_items.append(BalanceItem(user_id=uid, paid=val["paid"], owed=val["owed"], net=net))
        if net > 0:
            creditors.append([uid, net])
        elif net < 0:
            debtors.append([uid, -net])

    settlements = []
    i, j = 0, 0
    while i < len(debtors) and j < len(creditors):
        debtor, d_amt = debtors[i]
        creditor, c_amt = creditors[j]
        pay = min(d_amt, c_amt)
        settlements.append(Settlement(from_user=debtor, to_user=creditor, amount=pay))
        debtors[i][1] -= pay
        creditors[j][1] -= pay
        if debtors[i][1] == 0:
            i += 1
        if creditors[j][1] == 0:
            j += 1

    return BudgetSummary(balances=balance_items, settlements=settlements)
